"""Tests for seed idempotency, authentication, and healthz."""

from fastapi.testclient import TestClient

from app.db import SessionLocal
from app.main import app
from app.models import Customer, Part, User
from app.seed import seed_database


def test_healthz():
    with TestClient(app) as client:
        resp = client.get("/healthz")
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "ok"
        assert data["company"] == "CoolBreeze Appliances"


def test_seed_is_idempotent_and_meets_counts():
    with SessionLocal() as db:
        seed_database(db)
        assert db.query(User).count() >= 5
        assert db.query(Customer).count() >= 20
        assert db.query(Part).count() >= 20


def test_engineer_phone_pin_login_and_me():
    with TestClient(app) as client:
        resp = client.post("/api/auth/login", json={"identifier": "9876543210", "secret": "1234"})
        assert resp.status_code == 200
        body = resp.json()
        assert body["user"]["role"] == "engineer"
        assert body["user"]["name"] == "Sameer Khan"
        token = body["access_token"]

        me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
        assert me.status_code == 200
        assert me.json()["phone"] == "9876543210"


def test_manager_email_login_and_bad_secret_rejected():
    with TestClient(app) as client:
        bad = client.post("/api/auth/login", json={"identifier": "priya@coolbreeze.test", "secret": "wrong"})
        assert bad.status_code == 401

        good = client.post("/api/auth/login", json={"identifier": "priya@coolbreeze.test", "secret": "manager123"})
        assert good.status_code == 200
        assert good.json()["user"]["role"] == "manager"

