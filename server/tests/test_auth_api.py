import time

import pytest
from fastapi.testclient import TestClient

from app import auth_foundation
from app.main import app
from app.config import settings


@pytest.fixture
def auth_client(tmp_path, monkeypatch):
    db_path = tmp_path / "comicbox.sqlite3"
    auth_foundation.migrate_auth_schema(db_path)
    auth_foundation.create_initial_administrator(db_path, "lotus", "correct-horse-battery")
    monkeypatch.setattr(settings, "database_path", db_path)
    with TestClient(app) as client:
        yield client, db_path


def test_login_me_logout_flow(auth_client):
    client, db_path = auth_client
    unauthenticated = client.get("/api/auth/me")
    assert unauthenticated.status_code == 200
    assert unauthenticated.json() == {"authenticated": False}

    failed = client.post("/api/auth/login", json={"username": "lotus", "password": "wrong-password-123"})
    assert failed.status_code == 401

    logged_in = client.post("/api/auth/login", json={"username": "lotus", "password": "correct-horse-battery"})
    assert logged_in.status_code == 200
    assert logged_in.json()["ok"] is True
    assert "comicbox_session" in client.cookies
    assert "httponly" in logged_in.headers.get("set-cookie", "").lower()

    me = client.get("/api/auth/me")
    assert me.status_code == 200
    assert me.json()["authenticated"] is True
    assert me.json()["user"]["username"] == "lotus"

    logout = client.post("/api/auth/logout", headers={"X-CSRF-Token": logged_in.json()["csrf_token"]})
    assert logout.status_code == 200
    assert client.get("/api/auth/me").json() == {"authenticated": False}
    status = auth_foundation.get_auth_status(db_path)
    assert status["active_session_count"] == 0


def test_logout_rejects_bad_csrf(auth_client):
    client, _ = auth_client
    login = client.post("/api/auth/login", json={"username": "lotus", "password": "correct-horse-battery"})
    assert login.status_code == 200
    response = client.post("/api/auth/logout", headers={"X-CSRF-Token": "not-the-token"})
    assert response.status_code == 403
    assert client.get("/api/auth/me").json()["authenticated"] is True


def test_session_expires_after_idle_timeout(tmp_path):
    db_path = tmp_path / "comicbox.sqlite3"
    auth_foundation.migrate_auth_schema(db_path)
    user_id = auth_foundation.create_initial_administrator(db_path, "lotus", "correct-horse-battery")
    token, _ = auth_foundation.create_session_record(db_path, user_id)
    import sqlite3
    with sqlite3.connect(db_path) as db:
        db.execute("UPDATE user_sessions SET last_seen_at=?", (time.time() - 1900,))
    assert auth_foundation.get_session_user(db_path, token, idle_timeout_seconds=1800) is None
    with sqlite3.connect(db_path) as db:
        assert db.execute("SELECT revoked_at FROM user_sessions").fetchone()[0] is not None
