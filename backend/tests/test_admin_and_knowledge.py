"""API tests for admin/manager CRUD, CSV import, knowledge upload & search, reports, and role guards."""

from fastapi.testclient import TestClient

from app.main import app


def _token(client: TestClient, identifier: str, secret: str) -> dict[str, str]:
    res = client.post("/api/auth/login", json={"identifier": identifier, "secret": secret}).json()
    return {"Authorization": f"Bearer {res['access_token']}"}


def test_role_guard_blocks_engineer_from_admin_endpoints():
    with TestClient(app) as client:
        eng_headers = _token(client, "9876543210", "1234")
        resp = client.get("/api/reports/dashboard", headers=eng_headers)
        assert resp.status_code == 403
        resp2 = client.get("/api/admin/users", headers=eng_headers)
        assert resp2.status_code == 403


def test_dashboard_reports_and_csv_export():
    with TestClient(app) as client:
        mgr_headers = _token(client, "priya@coolbreeze.test", "manager123")
        dash = client.get("/api/reports/dashboard", headers=mgr_headers)
        assert dash.status_code == 200
        body = dash.json()
        assert body["kpis"]["jobs_closed"] >= 1
        assert "Illustrative assumption" in body["kpis"]["time_saved_assumption_note"]

        csv_resp = client.get("/api/reports/jobs.csv", headers=mgr_headers)
        assert csv_resp.status_code == 200
        assert "job_number,status,engineer" in csv_resp.text

        eng_rep = client.get("/api/reports/engineers", headers=mgr_headers)
        assert eng_rep.status_code == 200
        assert len(eng_rep.json()) >= 3

        gen_sum = client.post("/api/reports/daily-summary", headers=mgr_headers, json={})
        assert gen_sum.status_code == 200
        assert gen_sum.json()["scope"] == "team"


def test_admin_crud_csv_import_and_agent_config_guardrail():
    with TestClient(app) as client:
        adm_headers = _token(client, "admin@coolbreeze.test", "admin123")

        # CSV import
        csv_data = (
            "name,phone,address,city,preferred_language,serial_number,model,purchase_date,warranty_end\n"
            "Kiran Rao,9822200099,14 MG Road,Pune,Marathi,CBAC2026050199,CB-SAC-15T-INV,2026-05-01,2027-05-01\n"
        ).encode("utf-8")
        imp = client.post(
            "/api/admin/customers/import-csv",
            headers=adm_headers,
            files={"file": ("customers.csv", csv_data, "text/csv")},
        )
        assert imp.status_code == 200
        assert imp.json()["imported_customers"] == 1
        assert imp.json()["imported_assets"] == 1

        # Agent config update preserves always_require_readback=True
        cfg = client.get("/api/admin/agent-config", headers=adm_headers).json()["current"]
        upd = client.put(
            "/api/admin/agent-config",
            headers=adm_headers,
            json={
                "persona_name": "Saathi Pro",
                "voice_name": "Puck",
                "languages_enabled": cfg["languages_enabled"],
                "system_prompt_extra": "Always confirm customer phone.",
                "confidence_threshold": 0.8,
                "enabled_tools": cfg["enabled_tools"],
                "greeting_style": "warm_hinglish",
            },
        )
        assert upd.status_code == 200
        assert upd.json()["always_require_readback"] is True
        assert upd.json()["version"] == cfg["version"] + 1


def test_knowledge_upload_and_test_search():
    with TestClient(app) as client:
        adm_headers = _token(client, "admin@coolbreeze.test", "admin123")
        up = client.post(
            "/api/knowledge/upload",
            headers=adm_headers,
            data={"title": "R32 Pressure Guide", "source_type": "manual"},
            files={"file": ("r32.md", b"# R32 Charging\nNormal suction pressure for R32 is 115 to 130 PSI.", "text/markdown")},
        )
        assert up.status_code == 201
        doc_id = up.json()["id"]

        search = client.post(
            "/api/knowledge/search",
            headers=adm_headers,
            json={"query": "What documents are needed for warranty compressor claim?", "top_k": 3},
        )
        assert search.status_code == 200
        hits = search.json()["hits"]
        assert len(hits) >= 1

        del_resp = client.delete(f"/api/knowledge/{doc_id}", headers=adm_headers)
        assert del_resp.status_code == 200


def test_admin_can_assign_and_reassign_job_to_engineer():
    with TestClient(app) as client:
        adm_headers = _token(client, "admin@coolbreeze.test", "admin123")
        users = client.get("/api/admin/users", headers=adm_headers).json()
        sameer = next(u for u in users if u["phone"] == "9876543210")
        ravi = next(u for u in users if u["phone"] == "9876543211")
        customers = client.get("/api/admin/customers", headers=adm_headers).json()
        cust = customers[0]

        created = client.post(
            "/api/admin/jobs",
            headers=adm_headers,
            json={
                "engineer_id": sameer["id"],
                "customer_id": cust["id"],
                "asset_id": cust["assets"][0]["id"],
                "issue_description": "Assigned compressor inspection",
            },
        )
        assert created.status_code == 201, created.text
        job_id = created.json()["id"]
        assert created.json()["engineer_id"] == sameer["id"]

        # Sameer sees the newly assigned job
        sameer_headers = _token(client, "9876543210", "1234")
        sameer_jobs = client.get("/api/engineer/jobs", headers=sameer_headers).json()
        assert any(j["id"] == job_id for j in sameer_jobs)

        # Admin reassigns to Ravi
        reassigned = client.patch(
            f"/api/admin/jobs/{job_id}/assign",
            headers=adm_headers,
            json={"engineer_id": ravi["id"]},
        )
        assert reassigned.status_code == 200
        assert reassigned.json()["engineer_id"] == ravi["id"]


def test_system_prompt_matches_voice_gender():
    from app.db import SessionLocal
    from app.live.system_prompt import build_system_instruction
    from app.models import User

    with TestClient(app) as client:
        adm_headers = _token(client, "admin@coolbreeze.test", "admin123")
        base_cfg = {
            "persona_name": "Gayatri",
            "languages_enabled": ["Hinglish", "Hindi", "English", "Marathi", "Tamil"],
            "system_prompt_extra": "",
            "confidence_threshold": 0.75,
            "always_require_readback": True,
            "enabled_tools": [
                "find_customer",
                "get_assets_for_customer",
                "find_part",
                "check_warranty",
                "find_duplicate_job",
                "search_knowledge",
                "update_job_draft",
                "request_document",
                "check_stock",
                "propose_job_close",
                "confirm_job_close",
                "request_approval",
                "undo_last_action",
                "schedule_followup",
            ],
            "greeting_style": "warm_hinglish",
        }

        res_fem = client.put(
            "/api/admin/agent-config",
            headers=adm_headers,
            json={**base_cfg, "voice_name": "Kore"},
        )
        assert res_fem.status_code == 200

        with SessionLocal() as db:
            eng = db.query(User).filter(User.phone == "9876543210").first()
            assert eng is not None
            fem_prompt = build_system_instruction(db, eng)
            assert "Your name is Gayatri" in fem_prompt
            assert "FEMALE voice (Kore)" in fem_prompt
            assert "kar rahi hoon" in fem_prompt

        res_male = client.put(
            "/api/admin/agent-config",
            headers=adm_headers,
            json={**base_cfg, "voice_name": "Puck"},
        )
        assert res_male.status_code == 200

        with SessionLocal() as db:
            eng = db.query(User).filter(User.phone == "9876543210").first()
            assert eng is not None
            male_prompt = build_system_instruction(db, eng)
            assert "MALE voice (Puck)" in male_prompt
            assert "kar raha hoon" in male_prompt

        restore = client.put(
            "/api/admin/agent-config",
            headers=adm_headers,
            json={**base_cfg, "voice_name": "Kore"},
        )
        assert restore.status_code == 200


