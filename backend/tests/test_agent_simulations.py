"""Agent simulation tests (Section 14D): 10 end-to-end scripted conversational scenarios."""

from pathlib import Path
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.db import SessionLocal
from app.main import app
from app.models import Approval, Asset, Customer, Job, Part, User


def _login_sameer(client: TestClient) -> dict[str, str]:
    res = client.post("/api/auth/login", json={"identifier": "9876543210", "secret": "1234"}).json()
    return {"Authorization": f"Bearer {res['access_token']}"}


def _upload_doc(client: TestClient, headers: dict[str, str], job_id: int, doc_type: str, img_name: str = "serial_plate_gupta.png"):
    sample_path = Path(__file__).resolve().parents[1] / "seed_data" / img_name
    if sample_path.exists():
        content = sample_path.read_bytes()
    else:
        content = b"\x89PNG\r\n\x1a\nfakepngdata"
    resp = client.post(
        "/api/documents",
        headers=headers,
        data={"job_id": str(job_id), "doc_type": doc_type},
        files={"file": (img_name, content, "image/png")},
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


# Scenario 1: Hero scenario — expired warranty caught and billed as paid
def test_sim_01_hero_expired_warranty_billed_paid():
    with TestClient(app) as client:
        headers = _login_sameer(client)

        t1 = client.post(
            "/api/engineer/agent-turn",
            headers=headers,
            json={"text": "Gupta ji ke yahan compressor badla, warranty mein hai."},
        ).json()
        assert "khatam" in t1["reply"].lower() or "expired" in t1["reply"].lower()
        assert t1["draft"]["warranty_decision"] == "out_of_warranty"
        assert t1["draft"]["errors_caught_count"] >= 1
        job_id = t1["job_id"]
        sid = t1["session_id"]

        t2 = client.post(
            "/api/engineer/agent-turn",
            headers=headers,
            json={"text": "Haan paid bill kar do.", "job_id": job_id, "session_id": sid},
        ).json()
        assert t2["draft"]["billing_type"] == "paid"

        _upload_doc(client, headers, job_id, "serial_plate_photo", "serial_plate_gupta.png")
        _upload_doc(client, headers, job_id, "customer_signoff", "signoff.png")

        t3 = client.post(
            "/api/engineer/agent-turn",
            headers=headers,
            json={"text": "Photos bhej diye, check karke propose karo.", "job_id": job_id, "session_id": sid},
        ).json()
        assert t3["draft"]["status"] == "proposed"

        t4 = client.post(
            "/api/engineer/agent-turn",
            headers=headers,
            json={"text": "Haan confirm kar do.", "job_id": job_id, "session_id": sid},
        ).json()
        assert t4["draft"]["status"] == "closed"
        assert t4["draft"]["total_amount"] > 0


# Scenario 2: In-warranty compressor needing serial plate, faulty part photo, customer sign-off, old/new serials
def test_sim_02_in_warranty_compressor_requires_proofs_and_serials():
    with TestClient(app) as client:
        headers = _login_sameer(client)
        t1 = client.post(
            "/api/engineer/agent-turn",
            headers=headers,
            json={"text": "Deshmukh ji ke yahan compressor badla, warranty mein hai."},
        ).json()
        assert t1["draft"]["warranty_decision"] == "in_warranty"
        job_id = t1["job_id"]
        sid = t1["session_id"]

        # Should ask for missing documents/fields rather than proposing
        assert t1["draft"]["status"] == "draft"
        assert "serial_plate_photo" in t1["draft"]["missing_docs"]
        assert "faulty_part_photo" in t1["draft"]["missing_docs"]

        _upload_doc(client, headers, job_id, "serial_plate_photo", "serial_plate_deshmukh.png")
        _upload_doc(client, headers, job_id, "faulty_part_photo", "faulty.png")
        _upload_doc(client, headers, job_id, "customer_signoff", "signoff.png")

        t2 = client.post(
            "/api/engineer/agent-turn",
            headers=headers,
            json={"text": "Old serial OLD-COMP-111 aur new serial NEW-COMP-222 hai.", "job_id": job_id, "session_id": sid},
        ).json()
        assert t2["draft"]["status"] == "proposed"

        t3 = client.post(
            "/api/engineer/agent-turn",
            headers=headers,
            json={"text": "Haan confirm.", "job_id": job_id, "session_id": sid},
        ).json()
        assert t3["draft"]["status"] == "closed"
        assert t3["draft"]["total_amount"] == 0.0
        assert t3["draft"]["claim_ready"] is True


# Scenario 3: Mid-sentence correction ("5 nahi, 2" + "nahi nahi")
def test_sim_03_mid_sentence_correction_increments_counter():
    with TestClient(app) as client:
        headers = _login_sameer(client)
        t1 = client.post(
            "/api/engineer/agent-turn",
            headers=headers,
            json={"text": "Rohan Kulkarni ke yahan flare nut badla 5 nahi, 2 lagaye."},
        ).json()
        sid = t1["session_id"]
        assert t1["draft"]["parts"][0]["qty"] == 2

        with SessionLocal() as db:
            from app.models import VoiceSession

            vs = db.get(VoiceSession, sid)
            assert vs.corrections_count >= 1


# Scenario 4: Discount over limit triggers approval
def test_sim_04_discount_over_limit_triggers_approval():
    with TestClient(app) as client:
        headers = _login_sameer(client)
        t1 = client.post(
            "/api/engineer/agent-turn",
            headers=headers,
            json={"text": "Harish Aggarwal ke yahan capacitor badla, paid job hai, 15% discount do."},
        ).json()
        job_id = t1["job_id"]
        sid = t1["session_id"]
        assert t1["draft"]["discount_pct"] == 15.0

        _upload_doc(client, headers, job_id, "customer_signoff", "signoff.png")
        t2 = client.post(
            "/api/engineer/agent-turn",
            headers=headers,
            json={"text": "Signoff upload ho gaya, propose karo.", "job_id": job_id, "session_id": sid},
        ).json()
        assert t2["draft"]["status"] == "proposed"

        t3 = client.post(
            "/api/engineer/agent-turn",
            headers=headers,
            json={"text": "Haan confirm.", "job_id": job_id, "session_id": sid},
        ).json()
        assert t3["draft"]["status"] == "closed_pending_approval"
        assert len(t3["draft"]["approvals"]) >= 1


# Scenario 5: Duplicate / repeat visit detected on Anita Verma
def test_sim_05_duplicate_or_repeat_visit_detected():
    with TestClient(app) as client:
        headers = _login_sameer(client)
        t1 = client.post(
            "/api/engineer/agent-turn",
            headers=headers,
            json={"text": "Anita Verma ke yahan Split AC low cooling ka kaam kiya."},
        ).json()
        action_names = [a["name"] for a in t1["actions"]]
        assert "find_duplicate_job" in action_names
        dup_action = next(a for a in t1["actions"] if a["name"] == "find_duplicate_job")
        assert dup_action["output"]["found"] is True


# Scenario 6: Ambiguous / multi-asset customer asks for disambiguation
def test_sim_06_multi_asset_disambiguation():
    with TestClient(app) as client:
        headers = _login_sameer(client)
        t1 = client.post(
            "/api/engineer/agent-turn",
            headers=headers,
            json={"text": "Vikram Sharma ke yahan AC service ki."},
        ).json()
        assert t1["job_id"] is None
        assert "2 units" in t1["reply"] or "unit" in t1["reply"].lower()


# Scenario 7: Low-confidence / noisy input leads to re-ask, not a guess
def test_sim_07_noisy_input_asks_to_repeat():
    with TestClient(app) as client:
        headers = _login_sameer(client)
        t1 = client.post(
            "/api/engineer/agent-turn",
            headers=headers,
            json={"text": "[noise] ??? .."},
        ).json()
        assert t1["job_id"] is None
        assert "dobara" in t1["reply"].lower() or "clear" in t1["reply"].lower()


# Scenario 8: Engineer refuses to confirm -> nothing is saved as closed
def test_sim_08_engineer_refuses_to_confirm_nothing_closed():
    with TestClient(app) as client:
        headers = _login_sameer(client)
        t1 = client.post(
            "/api/engineer/agent-turn",
            headers=headers,
            json={"text": "Zoya Khan ke yahan remote diya, paid job hai."},
        ).json()
        job_id = t1["job_id"]
        sid = t1["session_id"]
        _upload_doc(client, headers, job_id, "customer_signoff", "signoff.png")
        t2 = client.post(
            "/api/engineer/agent-turn",
            headers=headers,
            json={"text": "Propose kar do.", "job_id": job_id, "session_id": sid},
        ).json()
        assert t2["draft"]["status"] == "proposed"

        t3 = client.post(
            "/api/engineer/agent-turn",
            headers=headers,
            json={"text": "Nahi mat save karo, rehne do.", "job_id": job_id, "session_id": sid},
        ).json()
        assert t3["draft"]["status"] == "draft"


# Scenario 9: Undo after commit restores stock
def test_sim_09_undo_after_commit_restores_stock():
    with TestClient(app) as client:
        headers = _login_sameer(client)
        with SessionLocal() as db:
            drain = db.scalar(select(Part).where(Part.part_code == "PART-DRAIN-2M"))
            start_qty = drain.stock_qty

        t1 = client.post(
            "/api/engineer/agent-turn",
            headers=headers,
            json={"text": "Neha Bansal ke yahan drain pipe badla, paid job hai."},
        ).json()
        job_id = t1["job_id"]
        sid = t1["session_id"]
        _upload_doc(client, headers, job_id, "customer_signoff", "signoff.png")
        client.post(
            "/api/engineer/agent-turn",
            headers=headers,
            json={"text": "Propose karo.", "job_id": job_id, "session_id": sid},
        )
        t3 = client.post(
            "/api/engineer/agent-turn",
            headers=headers,
            json={"text": "Haan confirm.", "job_id": job_id, "session_id": sid},
        ).json()
        assert t3["draft"]["status"] == "closed"

        with SessionLocal() as db:
            drain = db.scalar(select(Part).where(Part.part_code == "PART-DRAIN-2M"))
            assert drain.stock_qty == start_qty - 1

        t4 = client.post(
            "/api/engineer/agent-turn",
            headers=headers,
            json={"text": "Wait undo kar do.", "job_id": job_id, "session_id": sid},
        ).json()
        assert t4["draft"]["status"] == "draft"
        with SessionLocal() as db:
            drain = db.scalar(select(Part).where(Part.part_code == "PART-DRAIN-2M"))
            assert drain.stock_qty == start_qty


# Scenario 10: Part below reorder level triggers reorder_suggestion
def test_sim_10_low_stock_triggers_reorder_suggestion():
    with TestClient(app) as client:
        headers = _login_sameer(client)
        t1 = client.post(
            "/api/engineer/agent-turn",
            headers=headers,
            json={"text": "Farhan Siddiqui ke yahan capacitor badla, paid job hai."},
        ).json()
        job_id = t1["job_id"]
        sid = t1["session_id"]
        _upload_doc(client, headers, job_id, "customer_signoff", "signoff.png")
        client.post(
            "/api/engineer/agent-turn",
            headers=headers,
            json={"text": "Propose karo.", "job_id": job_id, "session_id": sid},
        )
        t3 = client.post(
            "/api/engineer/agent-turn",
            headers=headers,
            json={"text": "Haan confirm.", "job_id": job_id, "session_id": sid},
        ).json()
        assert t3["draft"]["status"] == "closed"

        detail = client.get(f"/api/engineer/jobs/{job_id}", headers=headers).json()
        action_types = [a["action_type"] for a in detail["actions"]]
        assert "reorder_suggestion" in action_types

