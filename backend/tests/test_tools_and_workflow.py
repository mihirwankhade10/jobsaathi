"""Tool execution, workflow transition, idempotency, approval resume, and permission tests."""

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.db import SessionLocal
from app.domain.workflow import confirm_job_close, propose_job_close, undo_last_commit
from app.live.tools import SessionContext, execute_tool
from app.main import app
from app.models import Approval, Asset, Customer, Job, Part, User


def test_cannot_commit_job_without_propose():
    with SessionLocal() as db:
        sameer = db.scalar(select(User).where(User.email == "sameer@coolbreeze.test"))
        gupta = db.scalar(select(Customer).where(Customer.phone == "9811100001"))
        asset = db.scalar(select(Asset).where(Asset.customer_id == gupta.id))
        job = Job(
            job_number="JOB-TEST-NOPROP",
            engineer_id=sameer.id,
            customer_id=gupta.id,
            asset_id=asset.id,
            status="draft",
            issue_description="Compressor issue",
            resolution="Replaced compressor",
            billing_type="paid",
        )
        db.add(job)
        db.commit()

        res = confirm_job_close(db, job.id, sameer)
        assert res["ok"] is False
        assert "propose_job_close" in res["error"]


def test_fuzzy_match_hinglish_part_and_customer():
    with SessionLocal() as db:
        sameer = db.scalar(select(User).where(User.email == "sameer@coolbreeze.test"))
        ctx = SessionContext(engineer=sameer)

        c_res = execute_tool(db, ctx, "find_customer", {"query": "Gupta ji"})
        assert c_res["ok"] is True
        assert any("Gupta" in m["name"] for m in c_res["matches"])

        p_res = execute_tool(db, ctx, "find_part", {"spoken_name": "kampressar"})
        assert p_res["ok"] is True
        assert p_res["matches"][0]["part_code"] == "PART-COMP-15T"


def test_invalid_tool_args_return_clean_error():
    with SessionLocal() as db:
        sameer = db.scalar(select(User).where(User.email == "sameer@coolbreeze.test"))
        ctx = SessionContext(engineer=sameer)
        res = execute_tool(db, ctx, "check_stock", {"part_id": -1, "qty": 0})
        assert res["ok"] is False
        assert "Invalid arguments" in res["error"]


def test_engineer_cannot_access_other_engineer_job():
    with TestClient(app) as client:
        ravi_login = client.post("/api/auth/login", json={"identifier": "9876543211", "secret": "1234"}).json()
        sameer_login = client.post("/api/auth/login", json={"identifier": "9876543210", "secret": "1234"}).json()
        ravi_headers = {"Authorization": f"Bearer {ravi_login['access_token']}"}
        sameer_headers = {"Authorization": f"Bearer {sameer_login['access_token']}"}

        sameer_jobs = client.get("/api/engineer/jobs", headers=sameer_headers).json()
        assert len(sameer_jobs) > 0
        target_id = sameer_jobs[0]["id"]

        forbidden = client.get(f"/api/engineer/jobs/{target_id}", headers=ravi_headers)
        assert forbidden.status_code == 403


def test_idempotent_confirm_and_undo_restores_stock():
    with SessionLocal() as db:
        sameer = db.scalar(select(User).where(User.email == "sameer@coolbreeze.test"))
        cap = db.scalar(select(Part).where(Part.part_code == "PART-CAP-35"))
        initial_stock = cap.stock_qty

        ctx = SessionContext(engineer=sameer)
        cust = db.scalar(select(Customer).where(Customer.phone == "9811100009"))
        asset = db.scalar(select(Asset).where(Asset.customer_id == cust.id))
        upd = execute_tool(
            db,
            ctx,
            "update_job_draft",
            {
                "customer_id": cust.id,
                "asset_id": asset.id,
                "issue_description": "Outdoor unit humming",
                "resolution": "Replaced capacitor",
                "billing_type": "paid",
                "parts": [{"part_id": cap.id, "qty": 1}],
            },
        )
        assert upd["ok"] is True
        job_id = upd["draft"]["job_id"]

        # Upload customer signoff directly via model for workflow test
        from app.models import JobDocument

        db.add(JobDocument(job_id=job_id, doc_type="customer_signoff", file_path="mock.jpg", verified=True))
        db.commit()

        prop = propose_job_close(db, job_id, sameer)
        assert prop["ok"] is True

        c1 = confirm_job_close(db, job_id, sameer)
        assert c1["ok"] is True
        assert c1["already_committed"] is False
        db.refresh(cap)
        assert cap.stock_qty == initial_stock - 1

        # Second confirm is idempotent -> stock NOT deducted twice!
        c2 = confirm_job_close(db, job_id, sameer)
        assert c2["ok"] is True
        assert c2["already_committed"] is True
        db.refresh(cap)
        assert cap.stock_qty == initial_stock - 1

        # Undo restores stock
        undone = undo_last_commit(db, job_id, sameer)
        assert undone["ok"] is True
        db.refresh(cap)
        assert cap.stock_qty == initial_stock


def test_approval_decision_resumes_closed_pending_approval_job():
    with TestClient(app) as client:
        priya_login = client.post("/api/auth/login", json={"identifier": "priya@coolbreeze.test", "secret": "manager123"}).json()
        headers = {"Authorization": f"Bearer {priya_login['access_token']}"}
        approvals = client.get("/api/approvals?status_filter=pending", headers=headers).json()
        assert len(approvals) >= 1
        target = approvals[0]
        resp = client.post(
            f"/api/approvals/{target['id']}/decision",
            headers=headers,
            json={"decision": "approved", "note": "Approved by Priya for loyal customer"},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["status"] == "approved"
        assert body["job_status"] == "closed"

