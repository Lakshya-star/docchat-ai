"""Shared pytest fixtures: isolated SQLite DB, isolated ChromaDB dir, and TestClient."""

import shutil
import tempfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

from app.config import settings
from app.database import Base, get_db
from app.main import app


@pytest.fixture()
def test_env(monkeypatch):
    """Create a fresh temporary SQLite DB and ChromaDB folder per test."""
    temp_dir = Path(tempfile.mkdtemp(prefix="docchat_test_"))
    db_path = temp_dir / "test.db"
    chroma_dir = temp_dir / "chroma"

    test_engine = create_engine(
        f"sqlite:///{db_path}",
        connect_args={"check_same_thread": False},
    )

    @event.listens_for(test_engine, "connect")
    def _enable_fk(dbapi_conn, _conn_record):
        cursor = dbapi_conn.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    TestingSessionLocal = sessionmaker(
        autocommit=False, autoflush=False, bind=test_engine
    )
    Base.metadata.create_all(bind=test_engine)

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    monkeypatch.setattr(settings, "CHROMA_PERSIST_DIR", str(chroma_dir))
    monkeypatch.setattr(settings, "JWT_SECRET_KEY", "test-jwt-secret-key-for-pytest")
    monkeypatch.setattr(settings, "RAZORPAY_KEY_ID", "rzp_test_12345")
    monkeypatch.setattr(settings, "RAZORPAY_KEY_SECRET", "test_razorpay_secret")
    monkeypatch.setattr(settings, "RAZORPAY_WEBHOOK_SECRET", "test_webhook_secret")

    with TestClient(app) as client:
        yield client, TestingSessionLocal

    app.dependency_overrides.clear()
    test_engine.dispose()
    shutil.rmtree(temp_dir, ignore_errors=True)
