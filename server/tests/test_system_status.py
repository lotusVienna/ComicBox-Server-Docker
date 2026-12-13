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


def test_memory_working_set_deducts_inactive_file_cache(monkeypatch):
    values = {
        "/sys/fs/cgroup/memory.current": "1000",
        "/sys/fs/cgroup/memory.stat": "anon 600\ninactive_file 250\nfile 300",
    }
    monkeypatch.setattr(main, "_read_text", lambda path: values.get(path))
    assert main._memory_usage_bytes() == (750, 250)


def test_container_uptime_returns_none_when_proc_unavailable(monkeypatch):
    original = main.Path.read_text
    def fake_read_text(path, *args, **kwargs):
        if str(path) in ("/proc/1/stat", "/proc/uptime"):
            raise OSError("not available")
        return original(path, *args, **kwargs)
    monkeypatch.setattr(main.Path, "read_text", fake_read_text)
    assert main._container_uptime_seconds() is None


def test_network_rate_is_unavailable_on_first_sample(monkeypatch, tmp_path):
    monkeypatch.setattr(main.Path, "read_text", lambda self, *a, **k: "Inter-| Receive | Transmit\n face |bytes packets errs drop fifo frame compressed multicast|bytes packets errs drop fifo colls carrier compressed\n eth0: 100 1 0 0 0 0 0 0 200 1 0 0 0 0 0 0\n")
    monkeypatch.setattr(main, "_NETWORK_PREVIOUS", None)
    result = main._container_network_bytes()
    assert result["rx_bytes"] == 100
    assert result["tx_bytes"] == 200
    assert result["rx_bytes_per_second"] is None


def test_gtb_health_does_not_expect_api_version(monkeypatch):
    class Response:
        status_code = 200
    class Client:
        def __init__(self, **kwargs): pass
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def get(self, *args, **kwargs): return Response()
    monkeypatch.setattr(main.security, "get_gtb_connection", lambda: {"base_url": "http://gtb", "token": "secret"})
    monkeypatch.setattr(main.httpx, "Client", Client)
    result = main._check_gtb_health()
    assert result["status"] == "connected"
    assert result["auth_status"] == "authenticated"
    assert result["http_status"] == 200
    assert "version" not in result


def test_gtb_health_distinguishes_invalid_token(monkeypatch):
    class Response:
        status_code = 401
    class Client:
        def __init__(self, **kwargs): pass
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def get(self, *args, **kwargs): return Response()
    monkeypatch.setattr(main.security, "get_gtb_connection", lambda: {"base_url": "http://gtb", "token": "bad"})
    monkeypatch.setattr(main.httpx, "Client", Client)
    result = main._check_gtb_health()
    assert result["status"] == "auth_failed"
    assert result["auth_status"] == "rejected"

