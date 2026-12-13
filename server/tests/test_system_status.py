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
    assert result["database"]["status"] == "accessible"
    assert result["database"]["integrity_checked"] is False
    assert result["database"]["check_type"] == "file_metadata"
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


def test_status_cache_reuses_value_until_ttl(monkeypatch):
    calls = {"count": 0}
    def loader():
        calls["count"] += 1
        return {"value": calls["count"]}
    key = "test-cache-status"
    main._STATUS_CACHE.pop(key, None)
    first = main._cached_status_value(key, 60, loader)
    second = main._cached_status_value(key, 60, loader)
    assert first == second == {"value": 1}
    assert calls["count"] == 1
    main._STATUS_CACHE.pop(key, None)


def test_network_stats_are_container_scoped():
    result = main._container_network_bytes()
    assert "available" in result
    assert "rx_bytes" in result and "tx_bytes" in result
    assert result["rx_bytes"] is None or result["rx_bytes"] >= 0
