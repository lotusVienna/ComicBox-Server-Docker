import asyncio
import sqlite3
from pathlib import Path

from app import main


def test_system_status_reports_real_mounts_and_database(tmp_path, monkeypatch):
    library = tmp_path / "library"
    data = tmp_path / "data"
    library.mkdir(); data.mkdir()
    db = data / "comicbox.sqlite3"
    with sqlite3.connect(db) as conn:
        conn.execute("CREATE TABLE sample (id INTEGER)")

    monkeypatch.setattr(main.settings, "library_root", library)
    monkeypatch.setattr(main.settings, "database_path", db)
    monkeypatch.setattr(main.security, "get_gtb_connection", lambda: None)
    monkeypatch.setattr(main, "_cpu_usage_percent", lambda: 12.5)

    result = asyncio.run(main.admin_system_status())
    assert result["service"]["status"] == "running"
    assert result["resources"]["scope"] == "container"
    assert result["resources"]["cpu_percent"] == 12.5
    assert result["storage"]["library"]["available"] is True
    assert result["storage"]["library"]["total_bytes"] > 0
    assert result["database"]["status"] == "ok"
    assert result["database"]["size_bytes"] > 0
    assert result["gtb"]["status"] == "unpaired"
    assert result["resources"]["host_metrics_available"] is False


def test_system_status_handles_missing_library_and_database(tmp_path, monkeypatch):
    monkeypatch.setattr(main.settings, "library_root", tmp_path / "missing-library")
    monkeypatch.setattr(main.settings, "database_path", tmp_path / "missing" / "db.sqlite3")
    monkeypatch.setattr(main.security, "get_gtb_connection", lambda: None)
    result = asyncio.run(main.admin_system_status())
    assert result["storage"]["library"]["available"] is False
    assert result["database"]["status"] == "missing"
