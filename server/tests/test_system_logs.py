import csv
import io
import time

from fastapi.testclient import TestClient

from app.main import app, _record_log
from app import main, log_store

def make_authenticated_client():
    from app import auth_foundation
    from app.config import settings
    db = settings.database_path
    auth_foundation.migrate_auth_schema(db)
    status = auth_foundation.get_auth_status(db)
    if not status.get("administrator_exists"):
        auth_foundation.create_initial_administrator(db, "test-admin", "correct-horse-battery")
        username = "test-admin"
    else:
        import sqlite3
        with sqlite3.connect(db) as connection:
            row = connection.execute("SELECT username FROM users WHERE role='administrator' AND is_active=1 LIMIT 1").fetchone()
        username = row[0]
    client = TestClient(app)
    response = client.post("/api/auth/login", json={"username": username, "password": "correct-horse-battery"})
    assert response.status_code == 200, response.text
    client.headers.update({"X-CSRF-Token": response.json()["csrf_token"]})
    return client



def test_log_store_persists_and_filters(tmp_path):
    db = tmp_path / "logs.sqlite3"
    log_store.write_log(db, "INFO", "system", "service.started", "service online")
    log_store.write_log(db, "ERROR", "http", "request.failed", "request failed")
    result = log_store.query_logs(db, level="ERROR", page=1, page_size=10)
    assert result["total"] == 1
    assert result["items"][0]["event"] == "request.failed"
    assert result["counts"]["INFO"] == 1
    assert result["counts"]["ERROR"] == 1


def test_admin_logs_api_filters_and_paginates(tmp_path, monkeypatch):
    monkeypatch.setattr(main.settings, "database_path", tmp_path / "comicbox.sqlite3")
    for index in range(23):
        _record_log("INFO" if index % 2 == 0 else "WARNING", "library",
                    "scan.completed", f"scan item {index}")
    client = make_authenticated_client()
    response = client.get("/api/admin/logs?page=1&page_size=10&level=INFO")
    assert response.status_code == 200
    data = response.json()
    assert data["total"] == 12
    assert len(data["items"]) == 10
    assert data["pages"] == 2
    assert data["counts"]["WARNING"] == 11


def test_admin_logs_export_csv(tmp_path, monkeypatch):
    monkeypatch.setattr(main.settings, "database_path", tmp_path / "comicbox.sqlite3")
    _record_log("ERROR", "http", "request.server_error", "HTTP 500")
    response = make_authenticated_client().get("/api/admin/logs/export")
    assert response.status_code == 200
    assert "text/csv" in response.headers["content-type"]
    assert "request.server_error" in response.text
    assert "HTTP 500" in response.text


def test_admin_logs_cleanup_removes_old_entries(tmp_path, monkeypatch):
    db = tmp_path / "comicbox.sqlite3"
    monkeypatch.setattr(main.settings, "database_path", db)
    log_store.write_log(db, "INFO", "system", "old", "old event")
    with __import__("sqlite3").connect(db) as connection:
        connection.execute("UPDATE system_logs SET created_at=?", (time.time() - 200 * 86400,))
    response = make_authenticated_client().post("/api/admin/logs/cleanup", json={"older_than_days": 90})
    assert response.status_code == 200
    assert response.json()["deleted"] == 1
    assert make_authenticated_client().get("/api/admin/logs").json()["total"] == 1
