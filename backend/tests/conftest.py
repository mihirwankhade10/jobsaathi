"""Pytest configuration and shared fixtures."""

import os
import sys
from pathlib import Path

import pytest

# Ensure backend/ is importable
BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

# Use isolated test SQLite DB before importing app
TEST_DB = BACKEND_DIR / "test_jobsaathi.db"
os.environ["DATABASE_URL"] = f"sqlite:///{TEST_DB.as_posix()}"
os.environ["APP_ENV"] = "test"
os.environ["DEMO_MODE"] = "true"
os.environ["GEMINI_API_KEY"] = ""
os.environ["GOOGLE_GENAI_USE_VERTEXAI"] = "false"


@pytest.fixture(scope="session", autouse=True)
def setup_test_db():
    from app.db import SessionLocal, engine, init_db
    from app.seed import seed_database

    if TEST_DB.exists():
        TEST_DB.unlink()
    init_db()
    with SessionLocal() as db:
        seed_database(db)
    yield
    engine.dispose()
    if TEST_DB.exists():
        TEST_DB.unlink()

