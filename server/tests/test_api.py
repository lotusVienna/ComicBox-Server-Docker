from fastapi.testclient import TestClient
from app.main import app
from app import main
from pathlib import Path
import re
import zipfile
from io import BytesIO
from PIL import Image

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


def test_health():
    client = make_authenticated_client()
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"

def test_library_and_page_endpoint(tmp_path, monkeypatch):
    image = BytesIO()
    Image.new("RGB", (8, 8), "blue").save(image, "PNG")
    with zipfile.ZipFile(tmp_path / "demo.cbz", "w") as archive:
        archive.writestr("1.png", image.getvalue())
    monkeypatch.setattr(main.settings, "library_root", tmp_path)
    # The UUID index must use a writable test-local database, not the server default /data path.
    monkeypatch.setattr(main.settings, "database_path", tmp_path / "comicbox-test.sqlite3")
    monkeypatch.setattr(main.settings, "database_path", tmp_path / "comicbox-test.sqlite3")
    client = make_authenticated_client()
    import time
    response = client.get("/api/library")
    assert response.status_code == 200
    for _ in range(50):
        if response.json().get("count") == 1:
            break
        time.sleep(0.05)
        response = client.get("/api/library")
    assert response.json()["count"] == 1
    item = response.json()["items"][0]
    assert item["id"] == "demo.cbz"
    assert item["comic_id"]
    page = client.get("/api/comics/demo.cbz/pages/1")
    assert page.status_code == 200
    assert page.headers["content-type"] == "image/png"


def test_web_homepage():
    client = make_authenticated_client()
    response = client.get("/")
    assert response.status_code == 200
    assert "ComicBox" in response.text
    # Cache-busting versions change with frontend releases; verify the script is present
    # without coupling the test to a specific version string.
    assert re.search(r'<script src="/app\.js\?v=[^"]+" defer></script>', response.text)
    assert 'id="global-back"' in response.text
    assert 'id="folder-menu"' in response.text
    assert 'id="mobile-folder-drawer"' in response.text
    assert 'class="brand-mark"' in response.text
    assert 'src="/comicbox-logo.png?v=' in response.text
    assert "按主程序 A 模式浏览" not in response.text
    assert 'id="category-nav"' in response.text
    assert '开始阅读' in (client.get('/app.js').text)


def test_web_assets():
    client = make_authenticated_client()
    response = client.get("/app.js")
    assert response.status_code == 200
    logo = client.get("/comicbox-logo.png")
    assert logo.status_code == 200
    assert logo.headers["content-type"] == "image/png"
    assert "loadLibrary" in response.text
    assert "CACHE_KEY" in response.text
    assert "全部漫画库" in response.text
    assert "后台检查 NAS" in response.text
    assert "reader-page" in response.text
    assert "checkHealth" in response.text
    assert "function folderTree()" in response.text
    assert "function folderCover(folder)" in response.text
    assert "function scrollReader(direction)" in response.text
    assert "switchComic(1)" in response.text


def test_reading_progress_roundtrip(tmp_path, monkeypatch):
    image = BytesIO()
    Image.new("RGB", (8, 8), "blue").save(image, "PNG")
    with zipfile.ZipFile(tmp_path / "demo.cbz", "w") as archive:
        archive.writestr("1.png", image.getvalue())
    monkeypatch.setattr(main.settings, "library_root", tmp_path)
    monkeypatch.setattr(main.settings, "database_path", tmp_path / "comicbox-test.sqlite3")
    client = make_authenticated_client()
    saved = client.put("/api/comics/demo.cbz/progress", json={"page": 3})
    assert saved.status_code == 200
    assert saved.json()["page"] == 3
    import time
    payload = client.get("/api/library").json()
    for _ in range(50):
        if payload.get("items"):
            break
        time.sleep(0.05)
        payload = client.get("/api/library").json()
    item = payload["items"][0]
    assert item["last_page"] == 3


def test_folder_cover_priority_and_endpoint(tmp_path, monkeypatch):
    folder = tmp_path / "series"
    folder.mkdir()
    # Deliberately create a lower-priority numbered cover first.
    Image.new("RGB", (8, 8), "red").save(folder / "cover2.png")
    Image.new("RGB", (8, 8), "green").save(folder / "cover1.webp")
    Image.new("RGB", (8, 8), "blue").save(folder / "cover.jpg")
    monkeypatch.setattr(main.settings, "library_root", tmp_path)
    from app.library import find_folder_cover
    assert find_folder_cover(tmp_path, "series").name == "cover.jpg"
    (folder / "cover.jpg").unlink()
    assert find_folder_cover(tmp_path, "series").name == "cover1.webp"
    client = make_authenticated_client()
    response = client.get("/api/folders/series/cover")
    assert response.status_code == 200
    assert response.headers["content-type"] == "image/webp"
    assert client.get("/api/folders/../cover").status_code in (404, 422)


def test_reader_scroll_setting_and_metadata_sorting():
    client = make_authenticated_client()
    page = client.get("/")
    assert 'id="scroll-step"' in page.text
    script = client.get("/app.js").text
    assert "SCROLL_KEY" in script
    assert "getScrollStep()" in script
    assert "compareComic" in script
    assert "/api/folders/" in script


def test_mobile_library_controls():
    client = make_authenticated_client()
    response = client.get("/")
    assert response.status_code == 200
    html = response.text
    assert 'id="folder-menu"' in html
    assert 'id="drawer-backdrop"' in html
    assert 'id="mobile-sort-menu"' in html
    assert 'data-sort="recent"' in html
    assert 'data-sort="reading"' in html
    assert 'id="format"' not in html


def _write_test_cbx(path: Path, comic_id: str = "11111111-1111-4111-8111-111111111111"):
    import json
    image = BytesIO()
    Image.new("RGB", (8, 8), "purple").save(image, "PNG")
    page_bytes = image.getvalue()
    manifest = {
        "format": "CBX", "schema_version": 1, "comic_id": comic_id,
        "title": "Original title", "custom_name": "", "number": "",
        "page_count": 1, "reading_direction": "rtl", "created_at": "2026-01-01T00:00:00Z",
        "updated_at": "2026-01-01T00:00:00Z", "age_rating": "", "black_and_white": None,
        "characters": [], "genres": [], "tags": []
    }
    index = {"index_version": 1, "pages": [{"number": 1, "path": "pages/000001.png", "original_name": "page.png", "format": "png", "width": 8, "height": 8, "size": len(page_bytes), "animated": False}]}
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("manifest.json", __import__("json").dumps(manifest, ensure_ascii=False))
        archive.writestr("index.json", __import__("json").dumps(index))
        archive.writestr("pages/000001.png", page_bytes)
    return page_bytes


def test_single_cbx_metadata_edit_preserves_identity_index_and_pages(tmp_path, monkeypatch):
    monkeypatch.setattr(main.settings, "library_root", tmp_path)
    monkeypatch.setattr(main.settings, "database_path", tmp_path / "comicbox-test.sqlite3")
    monkeypatch.setattr(main.settings, "library_write_root", tmp_path)
    page_bytes = _write_test_cbx(tmp_path / "demo.cbx")
    client = make_authenticated_client()
    response = client.patch("/api/comics/demo.cbx/metadata", json={"changes": {"title": "新标题", "tags": ["测试", "科幻"]}})
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["ok"] is True
    assert result["comic_id"] == "11111111-1111-4111-8111-111111111111"
    assert result["backup"]
    with zipfile.ZipFile(tmp_path / "demo.cbx") as archive:
        manifest = __import__("json").loads(archive.read("manifest.json"))
        index = __import__("json").loads(archive.read("index.json"))
        assert archive.read("pages/000001.png") == page_bytes
    assert manifest["title"] == "新标题"
    assert manifest["comic_id"] == "11111111-1111-4111-8111-111111111111"
    assert manifest["page_count"] == 1
    assert index["pages"][0]["path"] == "pages/000001.png"
    assert client.get("/api/comics/demo.cbx/pages/1").content == page_bytes
    assert list((tmp_path / "cbx-backups").glob("*.cbx.bak"))


def test_batch_cbx_metadata_edit_only_changes_requested_fields(tmp_path, monkeypatch):
    monkeypatch.setattr(main.settings, "library_root", tmp_path)
    monkeypatch.setattr(main.settings, "database_path", tmp_path / "comicbox-test.sqlite3")
    monkeypatch.setattr(main.settings, "library_write_root", tmp_path)
    _write_test_cbx(tmp_path / "one.cbx", "11111111-1111-4111-8111-111111111111")
    _write_test_cbx(tmp_path / "two.cbx", "22222222-2222-4222-8222-222222222222")
    client = make_authenticated_client()
    response = client.post("/api/comics/metadata/batch", json={"comic_ids": ["one.cbx", "two.cbx"], "changes": {"language_iso": "zh-CN"}})
    assert response.status_code == 200, response.text
    assert response.json()["succeeded"] == 2
    for name in ("one.cbx", "two.cbx"):
        with zipfile.ZipFile(tmp_path / name) as archive:
            manifest = __import__("json").loads(archive.read("manifest.json"))
        assert manifest["language_iso"] == "zh-CN"
        assert manifest["title"] == "Original title"
        assert manifest["page_count"] == 1


def test_metadata_editor_rejects_protected_fields_and_path_traversal(tmp_path, monkeypatch):
    monkeypatch.setattr(main.settings, "library_root", tmp_path)
    monkeypatch.setattr(main.settings, "database_path", tmp_path / "comicbox-test.sqlite3")
    monkeypatch.setattr(main.settings, "library_write_root", tmp_path)
    _write_test_cbx(tmp_path / "demo.cbx")
    client = make_authenticated_client()
    protected = client.patch("/api/comics/demo.cbx/metadata", json={"changes": {"comic_id": "new-id"}})
    assert protected.status_code == 409
    traversal = client.patch("/api/comics/..%2Foutside.cbx/metadata", json={"changes": {"title": "x"}})
    assert traversal.status_code in {400, 404}


def test_batch_tag_add_and_remove_preserves_other_tags(tmp_path, monkeypatch):
    monkeypatch.setattr(main.settings, "library_root", tmp_path)
    monkeypatch.setattr(main.settings, "database_path", tmp_path / "comicbox-test.sqlite3")
    monkeypatch.setattr(main.settings, "library_write_root", tmp_path)
    _write_test_cbx(tmp_path / "tagged.cbx")
    with zipfile.ZipFile(tmp_path / "tagged.cbx", "r") as src:
        files = {info.filename: src.read(info.filename) for info in src.infolist()}
    manifest = __import__("json").loads(files["manifest.json"])
    manifest["tags"] = ["保留标签", "待移除"]
    files["manifest.json"] = __import__("json").dumps(manifest).encode()
    with zipfile.ZipFile(tmp_path / "tagged.cbx", "w") as dst:
        for name, data in files.items(): dst.writestr(name, data)
    client = make_authenticated_client()
    added = client.post("/api/comics/metadata/batch", json={"comic_ids": ["tagged.cbx"], "changes": {"tags": ["新增标签"]}, "list_operations": {"tags": "add"}})
    assert added.json()["succeeded"] == 1
    removed = client.post("/api/comics/metadata/batch", json={"comic_ids": ["tagged.cbx"], "changes": {"tags": ["待移除"]}, "list_operations": {"tags": "remove"}})
    assert removed.json()["succeeded"] == 1, removed.json()
    with zipfile.ZipFile(tmp_path / "tagged.cbx") as archive:
        tags = __import__("json").loads(archive.read("manifest.json"))["tags"]
    assert tags == ["保留标签", "新增标签"]


def test_metadata_edit_requires_explicit_write_mount(tmp_path, monkeypatch):
    monkeypatch.setattr(main.settings, "library_root", tmp_path)
    monkeypatch.setattr(main.settings, "database_path", tmp_path / "comicbox-test.sqlite3")
    monkeypatch.setattr(main.settings, "library_write_root", None)
    _write_test_cbx(tmp_path / "demo.cbx")
    response = make_authenticated_client().patch("/api/comics/demo.cbx/metadata", json={"changes": {"title": "No write"}})
    assert response.status_code == 503
    assert "只读模式" in response.json()["detail"]


def test_metadata_edit_rejects_mismatched_write_mount(tmp_path, monkeypatch):
    library = tmp_path / "library"
    write_mount = tmp_path / "other"
    library.mkdir(); write_mount.mkdir()
    monkeypatch.setattr(main.settings, "library_root", library)
    monkeypatch.setattr(main.settings, "library_write_root", write_mount)
    monkeypatch.setattr(main.settings, "database_path", tmp_path / "comicbox-test.sqlite3")
    _write_test_cbx(library / "demo.cbx")
    _write_test_cbx(write_mount / "demo.cbx", "33333333-3333-4333-8333-333333333333")
    response = make_authenticated_client().patch("/api/comics/demo.cbx/metadata", json={"changes": {"title": "Nope"}})
    assert response.status_code == 409
    with zipfile.ZipFile(library / "demo.cbx") as archive:
        assert __import__("json").loads(archive.read("manifest.json"))["title"] == "Original title"

def test_admin_gtb_connection_api_has_no_comicbox_admin_login_gate():
    # CB Server does not create or require a separate administrator session.
    response = make_authenticated_client().get("/api/admin/gtb/connection")
    assert response.status_code == 200
    assert response.json()["paired"] is False

    # The obsolete login endpoints are no longer part of the application.
    assert make_authenticated_client().get("/api/admin/auth/status").status_code == 404
    assert make_authenticated_client().post("/api/admin/auth/login", json={"password": "anything"}).status_code in (404, 405)



def test_admin_scan_status_uses_real_database_count(tmp_path, monkeypatch):
    monkeypatch.setattr(main.settings, "database_path", tmp_path / "scan-status.sqlite3")
    monkeypatch.setattr(main.settings, "library_root", tmp_path)
    main._ensure_library_tables(main.settings.database_path)
    with __import__("sqlite3").connect(str(main.settings.database_path)) as db:
        db.execute("INSERT INTO library_cache(comic_path,payload,file_mtime,file_size,updated_at) VALUES(?,?,?,?,?)",
                   ("sample.cbz", '{"title":"sample"}', 1, 10, 1))
    response = make_authenticated_client().get("/api/admin/scan/status")
    assert response.status_code == 200
    assert response.json()["indexed_count"] == 1
    assert "task" in response.json()


def test_scan_task_table_is_created_with_library_tables(tmp_path):
    import sqlite3
    db_path = tmp_path / "scan-tasks.sqlite3"
    main._ensure_library_tables(db_path)
    with sqlite3.connect(str(db_path)) as db:
        columns = {row[1] for row in db.execute("PRAGMA table_info(library_scan_tasks)")}
    assert {"task_id", "status", "total", "processed", "success", "failed"} <= columns


def test_full_scan_tracks_real_progress_and_file_failures(tmp_path, monkeypatch):
    import sqlite3
    import time
    import zipfile
    from io import BytesIO
    from PIL import Image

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

    image = BytesIO()
    Image.new("RGB", (8, 8), "purple").save(image, "PNG")
    with zipfile.ZipFile(tmp_path / "valid.cbz", "w") as archive:
        archive.writestr("1.png", image.getvalue())
    (tmp_path / "broken.cbz").write_bytes(b"not-a-zip")
    db_path = tmp_path / "scan-run.sqlite3"
    monkeypatch.setattr(main.settings, "library_root", tmp_path)
    monkeypatch.setattr(main.settings, "database_path", db_path)
    main._ensure_library_tables(db_path)
    main._refresh_library_snapshot()
    status = make_authenticated_client().get("/api/admin/scan/status").json()
    assert status["task"]["status"] == "completed"
    assert status["task"]["total"] == 2
    assert status["task"]["processed"] == 2
    assert status["task"]["success"] == 1
    assert status["task"]["failed"] == 1
    assert status["indexed_count"] == 1
    with sqlite3.connect(str(db_path)) as db:
        assert db.execute("SELECT COUNT(*) FROM library_scan_tasks").fetchone()[0] == 1


def test_scan_control_endpoints_reject_when_no_task_running():
    from fastapi.testclient import TestClient
    from app.main import app
    client = make_authenticated_client()
    assert client.post('/api/admin/scan/pause').status_code == 409
    assert client.post('/api/admin/scan/resume').status_code == 409
    assert client.post('/api/admin/scan/cancel').status_code == 409


def test_scan_cancel_checkpoint_returns_false(monkeypatch):
    from app import main
    with main._scan_control:
        old_cancel = main._scan_cancel_requested
        old_pause = main._scan_pause_requested
        main._scan_cancel_requested = True
        main._scan_pause_requested = False
    try:
        assert main._scan_control_checkpoint() is False
    finally:
        with main._scan_control:
            main._scan_cancel_requested = old_cancel
            main._scan_pause_requested = old_pause
            main._scan_control.notify_all()


def test_incremental_scan_skips_unchanged_and_reports_file_diff(tmp_path, monkeypatch):
    import sqlite3
    import zipfile
    root = tmp_path / "library"
    root.mkdir()
    def make_archive(name, payload):
        with zipfile.ZipFile(root / name, "w") as archive:
            archive.writestr("001.jpg", payload)
    make_archive("keep.cbz", b"old")
    make_archive("remove.cbz", b"remove")
    make_archive("unchanged.cbz", b"same")
    db_path = tmp_path / "incremental.sqlite3"
    monkeypatch.setattr(main.settings, "library_root", root)
    monkeypatch.setattr(main.settings, "database_path", db_path)
    main._ensure_library_tables(db_path)
    main._refresh_library_snapshot("full")
    make_archive("keep.cbz", b"changed-payload")
    (root / "remove.cbz").unlink()
    make_archive("new.cbz", b"new")
    main._refresh_library_snapshot("incremental")
    state = main._scan_state_snapshot()
    assert state["status"] == "completed"
    assert state["added"] == 1
    assert state["changed"] == 1
    assert state["removed"] == 1
    assert state["unchanged"] == 1
    with sqlite3.connect(str(db_path)) as db:
        paths = {row[0] for row in db.execute("SELECT comic_path FROM library_cache")}
    assert paths == {"keep.cbz", "new.cbz", "unchanged.cbz"}


def test_incremental_scan_preserves_last_good_row_for_corrupt_existing_archive(tmp_path, monkeypatch):
    import sqlite3
    import zipfile
    root = tmp_path / "library"
    root.mkdir()
    archive_path = root / "stable.cbz"
    with zipfile.ZipFile(archive_path, "w") as archive:
        archive.writestr("001.jpg", b"image")
    db_path = tmp_path / "incremental-error.sqlite3"
    monkeypatch.setattr(main.settings, "library_root", root)
    monkeypatch.setattr(main.settings, "database_path", db_path)
    main._ensure_library_tables(db_path)
    main._refresh_library_snapshot("full")
    with sqlite3.connect(str(db_path)) as db:
        original = db.execute("SELECT payload FROM library_cache WHERE comic_path='stable.cbz'").fetchone()[0]
    archive_path.write_bytes(b"not a zip archive")
    main._refresh_library_snapshot("incremental")
    with sqlite3.connect(str(db_path)) as db:
        retained = db.execute("SELECT payload FROM library_cache WHERE comic_path='stable.cbz'").fetchone()[0]
        errors = db.execute("SELECT COUNT(*) FROM library_scan_errors WHERE comic_path='stable.cbz'").fetchone()[0]
    assert retained == original
    assert errors == 1
    assert main._scan_state_snapshot()["failed"] == 1


def test_service_startup_does_not_trigger_automatic_scan(tmp_path, monkeypatch):
    # Startup must prepare persistent state without launching a full library scan.
    db_path = tmp_path / "startup.sqlite3"
    monkeypatch.setattr(main.settings, "database_path", db_path)
    monkeypatch.setattr(main, "_load_runtime_config", lambda: None)
    monkeypatch.setattr(main, "_start_library_refresh", lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("startup must not start a scan")))
    monkeypatch.setattr(main.log_store, "ensure_log_table", lambda *args, **kwargs: None)
    monkeypatch.setattr(main, "_record_log", lambda *args, **kwargs: None)

    main._startup_library_cache()

    assert db_path.exists()
    with __import__("sqlite3").connect(str(db_path)) as db:
        state = db.execute("SELECT scanning FROM library_cache_state WHERE id=1").fetchone()
    assert state == (0,)

def test_admin_directories_returns_real_directories_and_direct_comic_counts(tmp_path, monkeypatch):
    root = tmp_path / "library"
    (root / "Series A" / "Volumes").mkdir(parents=True)
    (root / "Series A" / "one.cbz").write_bytes(b"not scanned; directory listing only")
    (root / "root.cbx").write_bytes(b"placeholder")
    (root / "Series A" / "Volumes" / "two.cbz").write_bytes(b"placeholder")
    outside = tmp_path / "outside"
    outside.mkdir()
    (root / "escape").symlink_to(outside, target_is_directory=True)
    monkeypatch.setattr(main, "_CONFIGURED_LIBRARY_MOUNT_ROOT", root.resolve())
    monkeypatch.setattr(main.settings, "library_root", root.resolve())

    response = make_authenticated_client().get("/api/admin/directories")
    assert response.status_code == 200
    data = response.json()
    assert data["current"] == str(root.resolve())
    assert data["active_root"] == str(root.resolve())
    assert data["comic_count"] == 1
    assert data["directory_count"] == 1
    assert data["recursive_comic_count"] == 3
    assert data["archive_bytes"] == len(b"not scanned; directory listing only") + len(b"placeholder") * 2
    assert data["storage"]["status"] == "available"
    assert data["directories"][0]["name"] == "Series A"
    assert data["directories"][0]["comic_count"] == 1
    assert data["directories"][0]["directory_count"] == 1
    assert data["directories"][0]["recursive_comic_count"] == 2
    assert data["directories"][0]["archive_bytes"] == len(b"not scanned; directory listing only") + len(b"placeholder")

    nested = make_authenticated_client().get("/api/admin/directories", params={"path": str(root / "Series A")})
    assert nested.status_code == 200
    assert nested.json()["comic_count"] == 1
    assert nested.json()["directories"][0]["name"] == "Volumes"

    forbidden = make_authenticated_client().get("/api/admin/directories", params={"path": str(outside)})
    assert forbidden.status_code == 400


def test_directory_search_sort_storage_and_index_status(tmp_path, monkeypatch):
    from app.main import _ensure_library_tables
    from app import main
    (tmp_path / "large").mkdir()
    (tmp_path / "small").mkdir()
    (tmp_path / "large" / "one.cbz").write_bytes(b"x" * 100)
    (tmp_path / "large" / "two.cbx").write_bytes(b"x" * 200)
    (tmp_path / "small" / "three.cbz").write_bytes(b"x" * 10)
    db_path = tmp_path / "directory-test.sqlite3"
    monkeypatch.setattr(main.settings, "library_root", tmp_path)
    monkeypatch.setattr(main.settings, "database_path", db_path)
    monkeypatch.setattr(main, "_CONFIGURED_LIBRARY_MOUNT_ROOT", tmp_path)
    _ensure_library_tables(db_path)
    import sqlite3, time
    with sqlite3.connect(db_path) as db:
        db.execute(
            "INSERT INTO library_cache(comic_path,payload,file_mtime,file_size,updated_at) VALUES(?,?,?,?,?)",
            ("large/one.cbz", "{}", 0, 100, time.time())
        )
    response = make_authenticated_client().get("/api/admin/directories")
    assert response.status_code == 200
    data = response.json()
    large = next(item for item in data["directories"] if item["name"] == "large")
    small = next(item for item in data["directories"] if item["name"] == "small")
    assert large["recursive_comic_count"] == 2
    assert large["indexed_comic_count"] == 1
    assert large["unindexed_comic_count"] == 1
    assert large["index_status"] == "partial"
    assert small["indexed_comic_count"] == 0
    assert small["index_status"] == "not_indexed"
    assert data["storage"]["container_access"] == "available"
    assert data["storage"]["remote_nas_health"] == "unknown"
