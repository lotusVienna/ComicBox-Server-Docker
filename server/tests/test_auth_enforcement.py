import pytest
from fastapi.testclient import TestClient
from app import auth_foundation
from app.main import app
from app.config import settings

@pytest.fixture
def client_auth(tmp_path, monkeypatch):
    db=tmp_path/"auth.sqlite3"
    auth_foundation.migrate_auth_schema(db)
    auth_foundation.create_initial_administrator(db,"lotus","correct-horse-battery")
    monkeypatch.setattr(settings,"database_path",db)
    with TestClient(app) as client: yield client

def login(client):
    r=client.post("/api/auth/login",json={"username":"lotus","password":"correct-horse-battery"})
    assert r.status_code==200
    return r.json()["csrf_token"]

def test_library_and_comic_data_require_login(client_auth):
    c=client_auth
    library = c.get("/api/library")
    page = c.get("/api/comics/example.cbz/pages/1")
    cover = c.get("/api/folders/series/cover")
    assert library.status_code==401
    assert page.status_code==401
    assert cover.status_code==401
    assert library.headers.get("cache-control") == "private, no-store"
    assert page.headers.get("cache-control") == "private, no-store"
    assert cover.headers.get("cache-control") == "private, no-store"
    health = c.get("/api/health")
    assert health.status_code==200
    assert health.headers.get("cache-control") == "private, no-store"
    assert c.get("/").status_code==200
    login(c)
    assert c.get("/api/library").status_code!=401

def test_admin_api_requires_session(client_auth):
    c=client_auth
    assert c.get("/api/admin/system-status").status_code==401
    login(c)
    assert c.get("/api/admin/system-status").status_code!=401

def test_mutations_require_session_bound_csrf(client_auth):
    c=client_auth; csrf=login(c)
    assert c.post("/api/library/refresh").status_code==403
    assert c.post("/api/library/refresh",headers={"X-CSRF-Token":csrf}).status_code in {200,409}

def test_logout_rejects_bad_csrf(client_auth):
    c=client_auth; login(c)
    assert c.post("/api/auth/logout",headers={"X-CSRF-Token":"invalid"}).status_code==403
    assert c.get("/api/auth/me").json()["authenticated"] is True
