import zipfile
import asyncio
import sqlite3
import time
import json
import os
import shutil
import hashlib
import threading
import httpx
import platform
import socket
import datetime
from pydantic import BaseModel, Field
from pathlib import Path
from fastapi.staticfiles import StaticFiles
from fastapi import FastAPI, HTTPException, Query, Request, UploadFile, File
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response, FileResponse
from .config import settings
from . import security
from . import log_store
from . import database_admin
from . import auth_foundation

# Original Docker-mounted library root; never widen this boundary after UI path changes.
_CONFIGURED_LIBRARY_MOUNT_ROOT = settings.library_root.resolve()
from .library import get_page, inspect_archive, classify_comic, _archives, natural_key, find_folder_cover
from .cbx_metadata import update_cbx_manifest, sanitize_changes

app = FastAPI(title="ComicBox Server", version="1.0.0-alpha.1",
              description="Read-only ComicBox library API")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:8780"],
    allow_credentials=False,
    allow_methods=["GET"],
    allow_headers=["*"],
)




_PROCESS_STARTED_AT = time.time()
_STATUS_CACHE: dict[str, tuple[float, object]] = {}
_STATUS_CACHE_LOCK = threading.Lock()

def _cached_status_value(key: str, ttl: float, loader):
    now = time.monotonic()
    with _STATUS_CACHE_LOCK:
        cached = _STATUS_CACHE.get(key)
        if cached and now - cached[0] < ttl:
            return cached[1]
    value = loader()
    with _STATUS_CACHE_LOCK:
        _STATUS_CACHE[key] = (time.monotonic(), value)
    return value

def _read_text(path: str) -> str | None:
    try:
        return Path(path).read_text().strip()
    except (OSError, UnicodeError):
        return None

def _cgroup_memory_limit() -> int | None:
    for path in ("/sys/fs/cgroup/memory.max", "/sys/fs/cgroup/memory/memory.limit_in_bytes"):
        raw = _read_text(path)
        if raw and raw != "max":
            try:
                value = int(raw)
                if value < (1 << 60): return value
            except ValueError: pass
    return None

def _cpu_usage_percent() -> float | None:
    # Container CPU usage from cgroup v2/v1 counters; unavailable is explicit.
    try:
        raw = _read_text("/sys/fs/cgroup/cpu.stat")
        if raw:
            values = dict(line.split() for line in raw.splitlines() if len(line.split()) == 2)
            usage = int(values["usage_usec"])
            now = time.monotonic()
            previous = getattr(_cpu_usage_percent, "previous", None)
            _cpu_usage_percent.previous = (usage, now)
            if previous:
                delta_time = max(now - previous[1], 0.001)
                quota = _read_text("/sys/fs/cgroup/cpu.max") or "max 100000"
                q, period = quota.split()[:2]
                cores = (float(q) / float(period)) if q != "max" else (os.cpu_count() or 1)
                return round(max(0.0, min(100.0, (usage-previous[0]) / 1_000_000 / delta_time / max(cores, .01) * 100)), 1)
    except (OSError, ValueError, KeyError, ZeroDivisionError): pass
    return None

def _disk_info(path: Path) -> dict:
    try:
        usage = shutil.disk_usage(path)
        mount = _mount_details(path)
        return {"path": str(path), "available": path.exists(), "total_bytes": usage.total,
                "used_bytes": usage.used, "free_bytes": usage.free,
                "used_percent": round(usage.used / usage.total * 100, 1) if usage.total else 0,
                **mount, "error": None}
    except OSError as exc:
        return {"path": str(path), "available": False, "total_bytes": None, "used_bytes": None,
                "free_bytes": None, "used_percent": None, "error": type(exc).__name__}

def _database_health() -> dict:
    """Cheap metadata only. Full SQLite integrity checks are explicit/manual."""
    path = settings.database_path
    result = {"path": str(path), "exists": path.is_file(), "size_bytes": None,
              "wal_size_bytes": None, "shm_size_bytes": None, "status": "missing",
              "check_type": "file_metadata", "integrity_checked": False}
    try:
        if result["exists"]:
            result["size_bytes"] = path.stat().st_size
            for suffix, key in (("-wal", "wal_size_bytes"), ("-shm", "shm_size_bytes")):
                sidecar = Path(str(path) + suffix)
                result[key] = sidecar.stat().st_size if sidecar.exists() else 0
            # Opening read-only and reading schema metadata checks basic accessibility,
            # without running a full-table quick_check on every dashboard refresh.
            with sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=1) as conn:
                conn.execute("PRAGMA schema_version").fetchone()
            result["status"] = "accessible"
    except (OSError, sqlite3.Error): result["status"] = "error"
    return result

_NETWORK_PREVIOUS: tuple[int, int, float] | None = None
_NETWORK_PREVIOUS_LOCK = threading.Lock()

def _container_network_bytes() -> dict:
    global _NETWORK_PREVIOUS
    received = sent = 0
    interfaces = 0
    try:
        lines = Path("/proc/net/dev").read_text().splitlines()[2:]
        for line in lines:
            if ":" not in line: continue
            name, values = line.split(":", 1)
            if name.strip() == "lo": continue
            fields = values.split()
            if len(fields) >= 9:
                received += int(fields[0]); sent += int(fields[8]); interfaces += 1
    except (OSError, ValueError):
        return {"available": False, "rx_bytes": None, "tx_bytes": None, "interfaces": 0}
    now = time.monotonic()
    rx_rate = tx_rate = None
    with _NETWORK_PREVIOUS_LOCK:
        previous = _NETWORK_PREVIOUS
        _NETWORK_PREVIOUS = (received, sent, now)
    if previous:
        elapsed = now - previous[2]
        if elapsed > 0:
            rx_rate = round(max(0, received - previous[0]) / elapsed, 1)
            tx_rate = round(max(0, sent - previous[1]) / elapsed, 1)
    return {"available": interfaces > 0, "rx_bytes": received, "tx_bytes": sent,
            "rx_bytes_per_second": rx_rate, "tx_bytes_per_second": tx_rate,
            "interfaces": interfaces, "sample_interval_seconds": round(now-previous[2], 2) if previous else None}

def _container_uptime_seconds() -> int | None:
    """Estimate container PID 1 age from its proc start ticks and system uptime."""
    try:
        stat = Path("/proc/1/stat").read_text()
        # comm may contain spaces and parentheses; fields after the final ')' start at field 3.
        fields = stat[stat.rfind(")") + 2:].split()
        start_ticks = int(fields[19])  # proc stat field 22 (starttime)
        hz = os.sysconf(os.sysconf_names["SC_CLK_TCK"])
        uptime = float(Path("/proc/uptime").read_text().split()[0])
        return max(0, int(uptime - start_ticks / hz))
    except (OSError, ValueError, IndexError, KeyError, ZeroDivisionError):
        return None

def _memory_usage_bytes() -> tuple[int | None, int | None]:
    """Return Docker-like working-set usage and the reclaimable cache deducted."""
    current = None
    for path in ("/sys/fs/cgroup/memory.current", "/sys/fs/cgroup/memory/memory.usage_in_bytes"):
        raw = _read_text(path)
        if raw:
            try: current = int(raw); break
            except ValueError: pass
    if current is None:
        return None, None
    cache = 0
    stat = _read_text("/sys/fs/cgroup/memory.stat")
    if stat:
        values = dict(line.split() for line in stat.splitlines() if len(line.split()) == 2)
        try: cache = int(values.get("inactive_file", values.get("total_inactive_file", "0")))
        except ValueError: cache = 0
    return max(0, current-cache), cache

def _mount_details(path: Path) -> dict:
    """Identify the actual mount backing a path from the container mount table."""
    resolved = str(path.resolve())
    best = None
    try:
        for line in Path("/proc/self/mountinfo").read_text().splitlines():
            left, right = line.split(" - ", 1)
            fields, fs = left.split(), right.split()
            mountpoint = fields[4].replace("\\040", " ")
            if resolved == mountpoint or resolved.startswith(mountpoint.rstrip("/") + "/"):
                if best is None or len(mountpoint) > len(best["mountpoint"]):
                    best = {"mountpoint": mountpoint, "filesystem": fs[0], "source": fs[1] if len(fs)>1 else None}
    except (OSError, ValueError, IndexError):
        pass
    return best or {"mountpoint": None, "filesystem": None, "source": None}

def _process_count() -> int | None:
    try:
        return sum(1 for item in Path("/proc").iterdir() if item.name.isdigit())
    except OSError:
        return None

def _database_integrity_check() -> dict:
    path = settings.database_path
    if not path.is_file(): return {"status": "missing", "checked_at": time.time()}
    started = time.monotonic()
    try:
        with sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=5) as conn:
            result = conn.execute("PRAGMA quick_check").fetchone()[0]
        return {"status": "ok" if result == "ok" else "error", "detail": result,
                "duration_ms": round((time.monotonic()-started)*1000, 1), "checked_at": time.time()}
    except (OSError, sqlite3.Error) as exc:
        return {"status": "error", "detail": type(exc).__name__,
                "duration_ms": round((time.monotonic()-started)*1000, 1), "checked_at": time.time()}


def _record_log(level: str, category: str, event: str, message: str, source: str = "comicbox") -> None:
    """Best-effort persistent event logging; logging must never break core requests."""
    try:
        log_store.write_log(settings.database_path, level, category, event, message, source)
    except Exception:
        # Avoid recursive logging when the log database itself is unavailable.
        pass


@app.middleware("http")
async def _enforce_api_authentication(request: Request, call_next):
    """Protect application APIs and prevent browsers from caching API data."""
    path = request.url.path
    if not path.startswith("/api/"):
        return await call_next(request)

    public_paths = {"/api/health", "/api/auth/login", "/api/auth/me"}
    if path not in public_paths:
        user = _auth_current_user(request)
        if not user:
            return Response(content='{"detail":"需要登录后才能访问"}', status_code=401,
                            media_type="application/json", headers={"Cache-Control": "private, no-store"})
        if path.startswith("/api/admin/") and user.get("role") != "administrator":
            return Response(content='{"detail":"没有执行此操作的权限"}', status_code=403,
                            media_type="application/json", headers={"Cache-Control": "private, no-store"})
        if request.method.upper() not in {"GET", "HEAD", "OPTIONS"}:
            csrf_header = request.headers.get("x-csrf-token")
            if not auth_foundation.verify_csrf_token(user["csrf_token_hash"], csrf_header):
                return Response(content='{"detail":"CSRF 验证失败"}', status_code=403,
                                media_type="application/json", headers={"Cache-Control": "private, no-store"})

    response = await call_next(request)
    # Includes JSON APIs, image bytes, downloads, and login/session bootstrap responses.
    # Protected content must not be reused from the browser cache after logout.
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["Pragma"] = "no-cache"
    return response


@app.middleware("http")
async def _log_server_errors(request: Request, call_next):
    try:
        response = await call_next(request)
    except Exception as exc:
        _record_log("ERROR", "http", "request.exception",
                    f"{request.method} {request.url.path} raised {type(exc).__name__}: {exc}")
        raise
    if response.status_code >= 500:
        _record_log("ERROR", "http", "request.server_error",
                    f"{request.method} {request.url.path} returned HTTP {response.status_code}")
    return response


@app.get("/api/admin/logs")
def admin_logs(
    level: str | None = Query(default=None, max_length=16),
    category: str | None = Query(default=None, max_length=48),
    q: str | None = Query(default=None, max_length=200),
    start: float | None = Query(default=None, ge=0),
    end: float | None = Query(default=None, ge=0),
    page: int = Query(default=1, ge=1, le=1000000),
    page_size: int = Query(default=50, ge=10, le=100),
):
    if start is not None and end is not None and start > end:
        raise HTTPException(status_code=400, detail="开始时间不能晚于结束时间")
    return log_store.query_logs(settings.database_path, level=level, category=category,
                                q=q, start=start, end=end, page=page, page_size=page_size)


@app.get("/api/admin/logs/export")
def admin_logs_export(
    level: str | None = Query(default=None, max_length=16),
    category: str | None = Query(default=None, max_length=48),
    q: str | None = Query(default=None, max_length=200),
    start: float | None = Query(default=None, ge=0),
    end: float | None = Query(default=None, ge=0),
):
    import csv
    from io import StringIO
    rows = log_store.export_logs(settings.database_path, level=level, category=category,
                                 q=q, start=start, end=end)
    output = StringIO()
    writer = csv.writer(output)
    writer.writerow(["id", "timestamp", "level", "category", "event", "message", "source"])
    for row in rows:
        writer.writerow([row["id"], row["created_at"], row["level"], row["category"],
                         row["event"], row["message"], row["source"]])
    return Response(content="\\ufeff" + output.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="comicbox-system-logs.csv"' })


class LogCleanupRequest(BaseModel):
    older_than_days: int = Field(default=90, ge=1, le=3650)


@app.post("/api/admin/logs/cleanup")
def admin_logs_cleanup(payload: LogCleanupRequest):
    deleted = log_store.prune_logs(settings.database_path, payload.older_than_days)
    _record_log("WARNING", "system", "logs.cleanup",
                f"已清理超过 {payload.older_than_days} 天的历史日志，共删除 {deleted} 条")
    return {"ok": True, "deleted": deleted, "older_than_days": payload.older_than_days}


# GTB connection management is intentionally not protected by a separate
# ComicBox administrator-login system. Deployment/network access controls are
# responsible for restricting this administration UI; GTB Service Token remains
# encrypted at rest and is never returned to the browser.

@app.get("/api/admin/gtb/connection")
async def admin_gtb_connection():
    connection = security.get_gtb_connection()
    if not connection:
        return {"paired": False, "status": "unpaired"}
    return {"paired": True, "status": connection["status"], "base_url": connection["base_url"],
            "connected_at": connection["connected_at"], "last_checked_at": connection["last_checked_at"]}

@app.post("/api/admin/gtb/test")
async def admin_gtb_test(payload: dict):
    from urllib.parse import urlparse
    url = str(payload.get("base_url", "")).rstrip("/")
    token = str(payload.get("token", ""))
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username or parsed.password:
        raise HTTPException(status_code=400, detail="GTB 地址格式不正确")
    if len(token) < 32:
        raise HTTPException(status_code=400, detail="GTB Token 至少需要 32 个字符")
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(8.0, connect=3.0)) as client:
            response = await client.get(url + "/api/v1/health",
                                        headers={"X-GTB-Service-Token": token})
        if response.status_code != 200:
            raise HTTPException(status_code=502, detail=f"GTB 认证或健康检查失败：HTTP {response.status_code}")
        data = response.json()
        return {"valid": True, "service": data.get("service", "gallerytocbx"),
                "version": data.get("api_version", "unknown")}
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=502, detail=f"无法连接 GTB：{exc}") from exc

@app.post("/api/admin/gtb/connect")
async def admin_gtb_connect(payload: dict):
    result = await admin_gtb_test(payload)
    security.save_gtb_connection(str(payload["base_url"]), str(payload["token"]))
    _record_log("INFO", "gtb", "gtb.connected",
                f"已连接 GTB 服务：{str(payload['base_url']).rstrip('/')}")
    return {"paired": True, **result}

@app.post("/api/admin/gtb/disconnect")
async def admin_gtb_disconnect():
    security.clear_gtb_connection()
    _record_log("WARNING", "gtb", "gtb.disconnected", "已断开 GTB 服务连接")
    return {"paired": False}


# GTB is a separate private service. CBWeb is the only browser-facing UI.
_GALLERY_URL = os.environ.get("COMICBOX_GTB_URL", "http://gtb:8781").rstrip("/")
_GALLERY_TOKEN = os.environ.get("COMICBOX_GTB_SERVICE_TOKEN", "")
_GALLERY_STAGING_ROOT = Path(os.environ.get("COMICBOX_GALLERY_STAGING_ROOT", "/staging")).expanduser()
_GALLERY_IMPORT_ROOT = Path(os.environ.get("COMICBOX_GALLERY_IMPORT_ROOT", "/imports")).expanduser()
_gallery_client_timeout = httpx.Timeout(30.0, connect=5.0)
_gallery_completed_seen: set[str] = set()

def _gallery_root() -> Path:
    root = _GALLERY_STAGING_ROOT.resolve()
    if not root.is_dir():
        raise HTTPException(status_code=503, detail="GTB staging 目录不可用；请检查共享 staging volume")
    return root

def _gallery_to_sidecar(path_value: str | None) -> tuple[Path, str]:
    root = _gallery_root()
    candidate = Path(path_value or str(root)).expanduser()
    try:
        resolved = candidate.resolve(strict=True)
        relative = resolved.relative_to(root)
    except (OSError, ValueError) as exc:
        raise HTTPException(status_code=400, detail="输出目录必须位于 GTB staging 目录内") from exc
    if not resolved.is_dir():
        raise HTTPException(status_code=400, detail="输出路径不是目录")
    sidecar_path = "/staging" if str(relative) == "." else "/staging/" + relative.as_posix()
    return resolved, sidecar_path

def _sidecar_to_gallery(path_value: str | None) -> str:
    root = _gallery_root()
    raw = str(path_value or "/staging")
    if raw == "/staging":
        return str(root)
    if raw.startswith("/staging/"):
        relative = Path(raw[len("/staging/"):])
        candidate = (root / relative).resolve()
        try:
            candidate.relative_to(root)
            return str(candidate)
        except ValueError:
            pass
    return str(root)

def _file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()

async def _gallery_request(method: str, path: str, *, params=None, payload=None):
    saved = security.get_gtb_connection()
    if not saved:
        raise HTTPException(status_code=503, detail="尚未完成 GTB Service Token 配对")
    token = saved["token"]
    base_url = saved["base_url"]
    if len(token) < 32:
        raise HTTPException(status_code=503, detail="已保存的 GTB Service Token 无效，请重新配对")
    try:
        async with httpx.AsyncClient(timeout=_gallery_client_timeout) as client:
            response = await client.request(
                method, base_url + path, params=params, json=payload,
                headers={"X-GTB-Service-Token": token},
            )
        try:
            data = response.json()
        except ValueError:
            data = {"error": response.text[:1000]}
        if response.status_code >= 400:
            detail = data.get("error") or data.get("detail") or f"GTB 返回 HTTP {response.status_code}"
            raise HTTPException(status_code=response.status_code, detail=detail)
        return data
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=503, detail=f"GTB 下载服务暂不可用：{exc}") from exc

def _promote_gallery_output(output_path: str) -> str | None:
    staging = _gallery_root()
    source = Path(output_path).resolve()
    try:
        source.relative_to(staging)
    except ValueError:
        return None
    if not source.is_file() or source.suffix.lower() != ".cbx":
        return None
    try:
        with zipfile.ZipFile(source) as archive:
            if "manifest.json" not in archive.namelist() or archive.testzip() is not None:
                return None
    except (OSError, zipfile.BadZipFile):
        return None

    destination_root = _GALLERY_IMPORT_ROOT.resolve()
    if not destination_root.is_dir():
        raise HTTPException(status_code=503, detail="ComicBox-Imports 正式导入目录不可用")
    destination = destination_root / source.name
    if destination.exists():
        source_hash = _file_sha256(source)
        if _file_sha256(destination) == source_hash:
            return str(destination)
        destination = destination_root / f"{source.stem}-{source_hash[:8]}.cbx"
        if destination.exists():
            return str(destination)
    temp = destination.with_suffix(destination.suffix + ".part")
    shutil.copy2(source, temp)
    os.replace(temp, destination)
    return str(destination)

@app.get("/api/admin/gallery/state")
async def gallery_state():
    data = await _gallery_request("GET", "/api/v1/state")
    # Keep the GTB-configured path as the user-facing source of truth.
    # Convert a separate copy only for ComicBox's internal file promotion.
    gtb_save_dir = str(data.get("settings", {}).get("saveDir") or "/staging")
    data["settings"]["gtbSaveDir"] = gtb_save_dir
    data["settings"]["saveDir"] = _sidecar_to_gallery(gtb_save_dir)
    data["dataDir"] = str(_gallery_root())
    for job in data.get("jobs", []):
        if job.get("output"):
            output = str(job["output"])
            if output.startswith("/staging"):
                output = _sidecar_to_gallery(output)
            if job.get("status") == "done" and job.get("id") not in _gallery_completed_seen:
                imported = _promote_gallery_output(output)
                if imported:
                    job["output"] = imported
                    _gallery_completed_seen.add(job["id"])
                    _start_library_refresh()
                else:
                    job["output"] = output
            else:
                job["output"] = output
    return data

class GalleryJobRequest(BaseModel):
    url: str = Field(min_length=12, max_length=2048)

class GallerySettingsRequest(BaseModel):
    saveDir: str = Field(min_length=1, max_length=1024)
    minDelay: int = Field(default=2, ge=1, le=120)
    maxDelay: int = Field(default=5, ge=1, le=300)
    deleteTemp: bool = True
    autoResumeMinutes: int = Field(default=60, ge=0, le=1440)

@app.post("/api/admin/gallery/jobs")
async def gallery_add_job(payload: GalleryJobRequest):
    if not __import__("re").fullmatch(r"https?://(?:www\.)?e-hentai\.org/g/\d+/[0-9a-f]+/?(?:\?.*)?", payload.url.strip(), __import__("re").I):
        raise HTTPException(status_code=400, detail="目前只支持 E-Hentai 画廊地址")
    _gallery_root()  # Fail early when the dedicated writable target is not mounted.
    result = await _gallery_request("POST", "/api/v1/jobs", payload={"url": payload.url.strip()})
    _record_log("INFO", "gtb", "gallery.job.created", "已向 GTB 提交画廊下载任务")
    return result

@app.post("/api/admin/gallery/jobs/{job_id}/{action}")
async def gallery_job_action(job_id: str, action: str):
    if action not in {"pause", "resume", "remove"}:
        raise HTTPException(status_code=400, detail="不支持的任务操作")
    result = await _gallery_request("POST", f"/api/v1/jobs/{job_id}/{action}")
    _record_log("INFO", "gtb", f"gallery.job.{action}", f"已对 GTB 下载任务执行操作：{action}")
    return result

@app.post("/api/admin/gallery/settings")
async def gallery_save_settings(payload: GallerySettingsRequest):
    resolved, sidecar_path = _gallery_to_sidecar(payload.saveDir)
    if payload.maxDelay < payload.minDelay:
        raise HTTPException(status_code=400, detail="最大等待时间不能小于最小等待时间")
    body = payload.model_dump()
    body["saveDir"] = sidecar_path
    result = await _gallery_request("POST", "/api/v1/settings", payload=body)
    result["saveDir"] = str(resolved)
    return result

@app.get("/api/admin/gallery/dirs")
async def gallery_dirs(path: str | None = Query(default=None, max_length=1024)):
    resolved, sidecar_path = _gallery_to_sidecar(path)
    data = await _gallery_request("GET", "/api/dirs", params={"path": sidecar_path})
    root = _gallery_root()
    dirs = [{"name": name, "path": str(resolved / name)} for name in data.get("dirs", [])]
    return {"current": str(resolved), "parent": str(resolved.parent) if resolved != root else None, "directories": dirs}

@app.post("/api/admin/gallery/mkdir")
async def gallery_mkdir(payload: dict):
    resolved, sidecar_path = _gallery_to_sidecar(str(payload.get("path") or ""))
    name = str(payload.get("name", "")).strip()
    if not name or name.startswith(".") or "/" in name or "\\" in name or ".." in name:
        raise HTTPException(status_code=400, detail="文件夹名称不合法")
    return await _gallery_request("POST", "/api/mkdir", payload={"path": sidecar_path, "name": name})


# Persistent library snapshot: the Web UI reads SQLite immediately and never
# waits for a NAS walk. A background worker refreshes the snapshot.
_scan_lock = threading.Lock()
_scan_state_lock = threading.RLock()
_scan_control = threading.Condition(_scan_state_lock)
_scan_pause_requested = False
_scan_cancel_requested = False
_scan_state = {
    "running": False, "last_scan": 0.0, "error": None,
    "task_id": None, "scan_type": None, "status": "idle",
    "started_at": None, "finished_at": None, "total": 0,
    "processed": 0, "success": 0, "failed": 0,
    "current_file": None, "duration_seconds": 0.0, "paused": False,
    "added": 0, "changed": 0, "unchanged": 0, "removed": 0, "errors": 0,
}

def _ensure_library_tables(db_path: Path) -> None:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(str(db_path), timeout=10) as db:
        db.execute("""CREATE TABLE IF NOT EXISTS library_cache (
            comic_path TEXT PRIMARY KEY, payload TEXT NOT NULL,
            file_mtime REAL NOT NULL DEFAULT 0, file_size INTEGER NOT NULL DEFAULT 0,
            updated_at REAL NOT NULL)""")
        db.execute("""CREATE TABLE IF NOT EXISTS library_cache_state (
            id INTEGER PRIMARY KEY CHECK(id=1), last_scan REAL NOT NULL DEFAULT 0,
            scanning INTEGER NOT NULL DEFAULT 0, error TEXT)""")
        db.execute("INSERT OR IGNORE INTO library_cache_state(id,last_scan,scanning,error) VALUES(1,0,0,NULL)")
        db.execute("""CREATE TABLE IF NOT EXISTS library_scan_tasks (
            task_id TEXT PRIMARY KEY, scan_type TEXT NOT NULL, status TEXT NOT NULL,
            started_at REAL NOT NULL, finished_at REAL, total INTEGER NOT NULL DEFAULT 0,
            processed INTEGER NOT NULL DEFAULT 0, success INTEGER NOT NULL DEFAULT 0,
            failed INTEGER NOT NULL DEFAULT 0, current_file TEXT, error TEXT,
            duration_seconds REAL NOT NULL DEFAULT 0,
            added INTEGER NOT NULL DEFAULT 0, changed INTEGER NOT NULL DEFAULT 0,
            unchanged INTEGER NOT NULL DEFAULT 0, removed INTEGER NOT NULL DEFAULT 0,
            errors INTEGER NOT NULL DEFAULT 0)""")
        task_columns = {row[1] for row in db.execute("PRAGMA table_info(library_scan_tasks)")}
        for column in ("added", "changed", "unchanged", "removed", "errors"):
            if column not in task_columns:
                db.execute(f"ALTER TABLE library_scan_tasks ADD COLUMN {column} INTEGER NOT NULL DEFAULT 0")
        db.execute("CREATE INDEX IF NOT EXISTS idx_library_scan_tasks_started ON library_scan_tasks(started_at DESC)")
        db.execute("""CREATE TABLE IF NOT EXISTS library_scan_errors (
            id INTEGER PRIMARY KEY AUTOINCREMENT, task_id TEXT NOT NULL,
            comic_path TEXT NOT NULL, error_type TEXT NOT NULL, message TEXT NOT NULL,
            created_at REAL NOT NULL)""")
        db.execute("CREATE INDEX IF NOT EXISTS idx_library_scan_errors_task ON library_scan_errors(task_id, created_at DESC)")
        db.execute("""CREATE TABLE IF NOT EXISTS reading_progress (
            path TEXT PRIMARY KEY, page INTEGER NOT NULL DEFAULT 1, updated_at REAL NOT NULL)""")

def _cached_library(db_path: Path) -> tuple[list[dict], dict]:
    _ensure_library_tables(db_path)
    with sqlite3.connect(str(db_path), timeout=5) as db:
        rows = db.execute("SELECT payload FROM library_cache ORDER BY comic_path").fetchall()
        state = db.execute("SELECT last_scan,scanning,error FROM library_cache_state WHERE id=1").fetchone()
    items = []
    for (payload,) in rows:
        try:
            items.append(json.loads(payload))
        except (TypeError, json.JSONDecodeError):
            continue
    return items, {"last_scan": float(state[0] or 0), "scanning": bool(state[1]), "error": state[2]}

def _persist_scan_task(state: dict) -> None:
    try:
        with sqlite3.connect(str(settings.database_path), timeout=10) as db:
            db.execute("""INSERT OR REPLACE INTO library_scan_tasks
                (task_id,scan_type,status,started_at,finished_at,total,processed,success,failed,current_file,error,duration_seconds,added,changed,unchanged,removed,errors)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (state.get("task_id"), state.get("scan_type") or "full", state.get("status") or "idle",
                 state.get("started_at") or time.time(), state.get("finished_at"), int(state.get("total",0)),
                 int(state.get("processed",0)), int(state.get("success",0)), int(state.get("failed",0)),
                 state.get("current_file"), state.get("error"), float(state.get("duration_seconds",0)),
                 int(state.get("added",0)), int(state.get("changed",0)), int(state.get("unchanged",0)),
                 int(state.get("removed",0)), int(state.get("errors",state.get("failed",0)))))
    except sqlite3.Error as exc:
        _record_log("ERROR", "library", "scan.state_persist_failed", f"扫描任务状态保存失败：{exc}")


def _scan_state_snapshot() -> dict:
    with _scan_state_lock:
        result = dict(_scan_state)
    result["progress_percent"] = round(result["processed"] * 100 / result["total"], 1) if result["total"] else (100.0 if result["status"] == "completed" else 0.0)
    return result


def _scan_control_checkpoint() -> bool:
    """Cooperative pause/cancel checkpoint. Returns False when cancellation was requested."""
    global _scan_pause_requested, _scan_cancel_requested
    with _scan_control:
        while _scan_pause_requested and not _scan_cancel_requested:
            _scan_state["status"] = "paused"
            _scan_state["paused"] = True
            _scan_state["current_file"] = _scan_state.get("current_file")
            snapshot = dict(_scan_state)
            _scan_control.release()
            try:
                _persist_scan_task(snapshot)
            finally:
                _scan_control.acquire()
            _scan_control.wait(timeout=0.5)
        if _scan_cancel_requested:
            return False
        if _scan_state.get("status") == "paused":
            _scan_state["status"] = "running"
        _scan_state["paused"] = False
        return True


def _finish_scan_cancelled() -> None:
    global _scan_pause_requested, _scan_cancel_requested
    finished = time.time()
    with _scan_state_lock:
        _scan_state.update(running=False, status="cancelled", finished_at=finished,
                           current_file=None, paused=False,
                           error=None, duration_seconds=round(finished-float(_scan_state.get("started_at") or finished), 2))
        snapshot = dict(_scan_state)
    try:
        with sqlite3.connect(str(settings.database_path), timeout=10) as db:
            db.execute("UPDATE library_cache_state SET scanning=0,error=NULL WHERE id=1")
    finally:
        _persist_scan_task(snapshot)
        _record_log("WARNING", "library", "scan.cancelled", f"扫描任务已取消，原有索引保持不变：{snapshot.get('task_id')}")
        with _scan_control:
            _scan_pause_requested = False
            _scan_cancel_requested = False
            _scan_control.notify_all()


def _refresh_library_snapshot(scan_type: str = "full") -> None:
    if not _scan_lock.acquire(blocking=False):
        return
    global _scan_pause_requested, _scan_cancel_requested
    with _scan_control:
        _scan_pause_requested = False
        _scan_cancel_requested = False
    scan_started_at = time.time()
    task_id = datetime.datetime.now(datetime.timezone.utc).strftime("scan-%Y%m%dT%H%M%S-") + str(os.getpid())
    state = {"running": True, "last_scan": _scan_state.get("last_scan", 0.0), "error": None,
             "task_id": task_id, "scan_type": scan_type, "status": "running", "started_at": scan_started_at,
             "finished_at": None, "total": 0, "processed": 0, "success": 0, "failed": 0,
             "current_file": None, "duration_seconds": 0.0, "paused": False,
             "added": 0, "changed": 0, "unchanged": 0, "removed": 0, "errors": 0}
    with _scan_state_lock:
        _scan_state.update(state)
        initial_snapshot = dict(_scan_state)
    _persist_scan_task(initial_snapshot)
    _record_log("INFO", "library", "scan.started", f"开始扫描漫画目录：{settings.library_root}；任务：{task_id}")
    try:
        _ensure_library_tables(settings.database_path)
        with sqlite3.connect(str(settings.database_path), timeout=10) as db:
            db.execute("UPDATE library_cache_state SET scanning=1,error=NULL WHERE id=1")
        root = settings.library_root.resolve()
        if not root.is_dir():
            raise RuntimeError(f"漫画目录不可用：{root}")
        with sqlite3.connect(str(settings.database_path), timeout=10) as db:
            old_rows = db.execute("SELECT comic_path,payload,file_mtime,file_size FROM library_cache").fetchall()
        old = {}
        for rel, payload, mtime, size in old_rows:
            try:
                old[rel] = (json.loads(payload), float(mtime), int(size))
            except (TypeError, ValueError, json.JSONDecodeError):
                continue
        paths = list(_archives(root))
        with _scan_state_lock:
            _scan_state["total"] = len(paths)
            snapshot = dict(_scan_state)
        _persist_scan_task(snapshot)
        items = []
        discovered = set()
        now = time.time()
        # Incremental mode trusts the cached payload only when both mtime and size match.
        # Full mode reparses every archive. Failed existing files retain their last good row.
        for path in paths:
            if not _scan_control_checkpoint():
                _finish_scan_cancelled()
                return
            rel = None
            try:
                rel = path.relative_to(root).as_posix()
                discovered.add(rel)
                with _scan_state_lock:
                    _scan_state["current_file"] = rel
                    _scan_state["processed"] += 1
                st = path.stat()
                cached = old.get(rel)
                unchanged = bool(cached and cached[1] == st.st_mtime and cached[2] == st.st_size)
                if scan_type == "incremental" and unchanged:
                    item = dict(cached[0])
                    with _scan_state_lock:
                        _scan_state["unchanged"] += 1
                else:
                    item = inspect_archive(path, settings.max_archive_entries, settings.database_path)
                    item["id"] = rel
                    item["_absolute_path"] = str(path)
                    classify_comic(item, rel)
                    item.pop("_absolute_path", None)
                    with _scan_state_lock:
                        _scan_state["changed" if cached else "added"] += 1
                with sqlite3.connect(str(settings.database_path), timeout=5) as progress_db:
                    progress_row = progress_db.execute("SELECT page,updated_at FROM reading_progress WHERE path=?", (str(path.resolve()),)).fetchone()
                item["last_page"] = int(progress_row[0]) if progress_row else 0
                item["progress_updated"] = float(progress_row[1]) if progress_row else 0
                items.append((rel, item, st.st_mtime, st.st_size))
                with _scan_state_lock:
                    _scan_state["success"] += 1
            except (OSError, ValueError, zipfile.BadZipFile, KeyError, json.JSONDecodeError) as exc:
                with _scan_state_lock:
                    _scan_state["failed"] += 1
                    _scan_state["errors"] += 1
                _record_log("WARNING", "library", "scan.file_failed", f"扫描文件失败：{rel or path.name}；{type(exc).__name__}: {exc}")
                try:
                    with sqlite3.connect(str(settings.database_path), timeout=5) as error_db:
                        error_db.execute("INSERT INTO library_scan_errors(task_id,comic_path,error_type,message,created_at) VALUES(?,?,?,?,?)",
                                         (task_id, rel or path.name, type(exc).__name__, str(exc)[:1000], time.time()))
                        # Keep a bounded diagnostic history so repeated bad archives cannot grow the DB forever.
                        error_db.execute("DELETE FROM library_scan_errors WHERE id NOT IN (SELECT id FROM library_scan_errors ORDER BY id DESC LIMIT 5000)")
                except sqlite3.Error as db_exc:
                    _record_log("ERROR", "library", "scan.error_persist_failed", f"扫描错误记录保存失败：{db_exc}")
                if rel and rel in old:
                    items.append((rel, old[rel][0], old[rel][1], old[rel][2]))
            if _scan_state["processed"] % 10 == 0 or _scan_state["processed"] == _scan_state["total"]:
                _persist_scan_task(_scan_state_snapshot())
        if not _scan_control_checkpoint():
            _finish_scan_cancelled()
            return
        items.sort(key=lambda row: natural_key(row[1].get("title", "")))
        removed = set(old) - discovered
        with _scan_state_lock:
            _scan_state["removed"] = len(removed)
        with sqlite3.connect(str(settings.database_path), timeout=30) as db:
            db.execute("BEGIN IMMEDIATE")
            # Replace only the rows represented by the completed filesystem snapshot.
            # Missing files are pruned; unreadable existing files retain their prior payload.
            for rel in removed:
                db.execute("DELETE FROM library_cache WHERE comic_path=?", (rel,))
            for rel, item, mtime, size in items:
                db.execute("INSERT OR REPLACE INTO library_cache(comic_path,payload,file_mtime,file_size,updated_at) VALUES(?,?,?,?,?)",
                           (rel, json.dumps(item, ensure_ascii=False), mtime, size, now))
            db.execute("UPDATE library_cache_state SET last_scan=?,scanning=0,error=NULL WHERE id=1", (now,))
            db.commit()
        duration = round(time.time() - scan_started_at, 2)
        with _scan_state_lock:
            _scan_state.update(running=False, last_scan=now, error=None, status="completed", finished_at=time.time(),
                               current_file=None, duration_seconds=duration, paused=False)
            snapshot = dict(_scan_state)
        _persist_scan_task(snapshot)
        _record_log("INFO", "library", "scan.completed",
                    f"漫画库扫描完成：成功 {snapshot['success']}，失败 {snapshot['failed']}，耗时 {duration} 秒")
    except Exception as exc:
        try:
            with sqlite3.connect(str(settings.database_path), timeout=10) as db:
                db.execute("UPDATE library_cache_state SET scanning=0,error=? WHERE id=1", (str(exc),))
        except sqlite3.Error:
            pass
        with _scan_state_lock:
            _scan_state.update(running=False, error=str(exc), status="failed", finished_at=time.time(),
                               current_file=None, duration_seconds=round(time.time()-scan_started_at, 2))
            snapshot = dict(_scan_state)
        _persist_scan_task(snapshot)
        _record_log("ERROR", "library", "scan.failed", f"漫画库扫描失败：{type(exc).__name__}: {exc}")
    finally:
        with _scan_control:
            if _scan_state.get("status") in {"completed", "failed", "cancelled"}:
                _scan_pause_requested = False
                _scan_cancel_requested = False
                _scan_control.notify_all()
        _scan_lock.release()

def _start_library_refresh(scan_type: str = "full") -> bool:
    # Serialize the request-side check so two rapid clicks cannot queue two workers.
    with _scan_state_lock:
        if _scan_state.get("running"):
            return False
        if not _scan_lock.acquire(blocking=False):
            return False
        _scan_lock.release()
        _scan_state["running"] = True
        _scan_state["status"] = "starting"
        _scan_state["scan_type"] = scan_type
    worker = threading.Thread(target=_refresh_library_snapshot, args=(scan_type,), name="comicbox-library-refresh", daemon=True)
    worker.start()
    return True

@app.on_event("startup")
def _startup_library_cache() -> None:
    _load_runtime_config()
    # Phase 6.0: additive auth schema only. This does not enable HTTP authentication.
    auth_foundation.migrate_auth_schema(settings.database_path)
    _ensure_library_tables(settings.database_path)
    with sqlite3.connect(str(settings.database_path), timeout=10) as db:
        db.execute("UPDATE library_scan_tasks SET status='interrupted',finished_at=?,error='服务重启，扫描任务未完成' WHERE status='running'", (time.time(),))
        db.execute("UPDATE library_cache_state SET scanning=0 WHERE id=1")
    log_store.ensure_log_table(settings.database_path)
    _record_log("INFO", "system", "service.started",
                f"ComicBox Server 已启动，监听端口 {settings.port}")
    # Do not start a full scan automatically at service startup.
    # Scans are user-initiated from the Scan & Index page; cached index remains available.


@app.get("/api/admin/system-status")
async def admin_system_status():
    mem_total = _cgroup_memory_limit()
    mem_current, mem_cache = _memory_usage_bytes()
    cpu = _cpu_usage_percent()
    library_disk = _cached_status_value("disk:library:" + str(settings.library_root), 60, lambda: _disk_info(settings.library_root))
    data_disk = _cached_status_value("disk:data:" + str(settings.database_path.parent), 60, lambda: _disk_info(settings.database_path.parent))
    db = _cached_status_value("database:metadata:" + str(settings.database_path), 10, _database_health)
    gtb = await asyncio.to_thread(_cached_status_value, "gtb:health", 60, _check_gtb_health)
    network = _cached_status_value("network:container", 5, _container_network_bytes)
    return {
        "generated_at": time.time(),
        "service": {"name": "ComicBox Server", "status": "running", "host": socket.gethostname(),
                    "listen": f"{settings.host}:{settings.port}", "version": app.version,
                    "uptime_seconds": round(time.time()-_PROCESS_STARTED_AT),
                    "app_uptime_seconds": round(time.time()-_PROCESS_STARTED_AT),
                    "container_uptime_seconds": _container_uptime_seconds(), "runtime": "Docker container",
                    "process_count": _process_count(), "main_pid": os.getpid()},
        "resources": {"scope": "container", "cpu_percent": cpu, "cpu_sample_interval_seconds": 5,
                      "cpu_count_visible": os.cpu_count(),
                      "memory_current_bytes": mem_current, "memory_cache_bytes": mem_cache, "memory_limit_bytes": mem_total,
                      "memory_percent": round(mem_current/mem_total*100,1) if mem_current is not None and mem_total else None,
                      "host_metrics_available": False},
        "network": network,
        "storage": {"library": library_disk, "data": data_disk, "sample_interval_seconds": 60},
        "database": db, "gtb": gtb,
        "platform": {"system": platform.system(), "release": platform.release(), "python": platform.python_version()},
        "sampling": {"page_refresh_seconds": 5, "cpu_memory_seconds": 5,
                     "network_seconds": 5, "storage_seconds": 60, "gtb_seconds": 60,
                     "history_persisted": False, "network_rate_requires_two_samples": True}
    }

def _check_gtb_health() -> dict:
    """Check only the existing GTB health endpoint; GTB has no API-version contract."""
    gtb = {"configured": False, "status": "unpaired", "auth_status": "not_checked",
           "latency_ms": None, "http_status": None}
    try:
        connection = security.get_gtb_connection()
        if not connection:
            return gtb
        gtb["configured"] = True
        started = time.monotonic()
        with httpx.Client(timeout=httpx.Timeout(4.0, connect=2.0)) as client:
            response = client.get(connection["base_url"] + "/api/v1/health",
                headers={"X-GTB-Service-Token": connection["token"]})
        gtb["latency_ms"] = round((time.monotonic()-started)*1000, 1)
        gtb["http_status"] = response.status_code
        if response.status_code == 200:
            gtb.update(status="connected", auth_status="authenticated")
        elif response.status_code == 401:
            gtb.update(status="auth_failed", auth_status="rejected")
        elif response.status_code == 403:
            gtb.update(status="forbidden", auth_status="forbidden")
        elif response.status_code >= 500:
            gtb.update(status="service_error", auth_status="not_confirmed")
        else:
            gtb.update(status="http_error", auth_status="not_confirmed")
    except httpx.TimeoutException:
        if gtb["configured"]:
            gtb.update(status="timeout", auth_status="not_confirmed")
    except httpx.ConnectError:
        if gtb["configured"]:
            gtb.update(status="unavailable", auth_status="not_confirmed")
    except Exception:
        if gtb["configured"]:
            gtb.update(status="error", auth_status="not_confirmed")
    return gtb

@app.post("/api/admin/system-status/database-check")
def admin_system_status_database_check():
    result = _database_integrity_check()
    return result

@app.get("/api/admin/database")
def admin_database_info():
    info = _database_health()
    info["backup_directory"] = str(database_admin.backup_dir(settings.database_path))
    info["backups"] = database_admin.list_backups(settings.database_path)
    return info


@app.post("/api/admin/database/backups")
def admin_database_create_backup():
    try:
        item = database_admin.create_backup(settings.database_path)
        _record_log("INFO", "database", "database.backup.created", f"数据库备份已创建：{item['name']}")
        return {"ok": True, "backup": item}
    except (OSError, sqlite3.Error) as exc:
        _record_log("ERROR", "database", "database.backup.failed", f"数据库备份失败：{type(exc).__name__}")
        raise HTTPException(status_code=500, detail=f"数据库备份失败：{type(exc).__name__}")


@app.get("/api/admin/database/backups/{name}")
def admin_database_download_backup(name: str):
    if not database_admin._valid_backup_name(name): raise HTTPException(404, "备份不存在")
    path = database_admin.backup_dir(settings.database_path) / name
    if not path.is_file(): raise HTTPException(404, "备份不存在")
    return FileResponse(path, filename=name, media_type="application/vnd.sqlite3")


@app.delete("/api/admin/database/backups/{name}")
def admin_database_delete_backup(name: str):
    if not database_admin.delete_backup(settings.database_path, name): raise HTTPException(404, "备份不存在")
    _record_log("WARNING", "database", "database.backup.deleted", f"数据库备份已删除：{name}")
    return {"ok": True}


@app.post("/api/admin/database/restore")
async def admin_database_restore_backup(file: UploadFile = File(...)):
    import tempfile
    suffix = Path(file.filename or "backup.sqlite3").suffix.lower()
    if suffix not in {".sqlite3", ".db", ".sqlite"}: raise HTTPException(400, "仅支持 SQLite 数据库备份文件")
    temp_path = None
    try:
        with tempfile.NamedTemporaryFile(prefix="comicbox-restore-", suffix=".sqlite3", dir=settings.database_path.parent, delete=False) as tmp:
            temp_path = Path(tmp.name)
            total = 0
            while chunk := await file.read(1024 * 1024):
                total += len(chunk)
                if total > 2 * 1024 * 1024 * 1024: raise HTTPException(413, "备份文件不能超过 2 GB")
                tmp.write(chunk)
        result = database_admin.restore_backup(settings.database_path, temp_path, source_name=file.filename or temp_path.name)
        _record_log("WARNING", "database", "database.restore.completed", f"数据库已恢复并复检通过；来源：{result['source_name']}；记录数：{result['library_cache_count']}；恢复前备份：{result['safety_backup']}")
        return {"ok": True, **result}
    except HTTPException: raise
    except (OSError, sqlite3.Error) as exc:
        _record_log("ERROR", "database", "database.restore.failed", f"数据库恢复失败：{type(exc).__name__}")
        raise HTTPException(400, f"数据库恢复失败：{type(exc).__name__}")
    finally:
        if temp_path: temp_path.unlink(missing_ok=True)
        await file.close()


@app.get("/api/admin/settings")
def admin_settings():
    """Return read-only runtime configuration for the local admin UI."""
    library_root = settings.library_root
    database_path = settings.database_path
    try:
        library_ok = library_root.is_dir()
    except OSError:
        library_ok = False
    try:
        database_exists = database_path.is_file()
        database_size = database_path.stat().st_size if database_exists else 0
    except OSError:
        database_exists = False
        database_size = 0
    return {
        "library_root": str(library_root),
        "library_available": library_ok,
        "database_path": str(database_path),
        "database_exists": database_exists,
        "database_size": database_size,
        "host": settings.host,
        "port": settings.port,
        "max_archive_entries": settings.max_archive_entries,
        "config_source": "environment",
    }


class AuthLoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=128)
    password: str = Field(min_length=1, max_length=128)


_AUTH_LOGIN_FAILURES: dict[str, list[float]] = {}
_AUTH_LOGIN_LOCK = threading.Lock()
_AUTH_IDLE_TIMEOUT = 30 * 60
_AUTH_ABSOLUTE_TIMEOUT = 7 * 24 * 60 * 60
_AUTH_COOKIE_NAME = "comicbox_session"


def _auth_client_ip(request: Request) -> str:
    # Do not trust arbitrary forwarded headers; use the direct peer address.
    return request.client.host if request.client else ""


def _auth_cookie_secure(request: Request) -> bool:
    forwarded = request.headers.get("x-forwarded-proto", "").split(",", 1)[0].strip().lower()
    return request.url.scheme == "https" or forwarded == "https"


def _auth_current_user(request: Request) -> dict | None:
    return auth_foundation.get_session_user(
        settings.database_path, request.cookies.get(_AUTH_COOKIE_NAME),
        idle_timeout_seconds=_AUTH_IDLE_TIMEOUT,
    )


@app.get("/api/auth/me")
def auth_me(request: Request):
    user = _auth_current_user(request)
    if not user:
        return {"authenticated": False}
    return {"authenticated": True, "user": {"username": user["username"],
            "role": user["role"], "must_change_password": user["must_change_password"]},
            "csrf_token": request.cookies.get("comicbox_csrf", "")}


@app.post("/api/auth/login")
def auth_login(payload: AuthLoginRequest, request: Request, response: Response):
    ip = _auth_client_ip(request)
    now = time.time()
    with _AUTH_LOGIN_LOCK:
        attempts = [stamp for stamp in _AUTH_LOGIN_FAILURES.get(ip, []) if now - stamp < 900]
        _AUTH_LOGIN_FAILURES[ip] = attempts
        if len(attempts) >= 10:
            raise HTTPException(status_code=429, detail="登录尝试过于频繁，请 15 分钟后再试")
    result = auth_foundation.authenticate_user(
        settings.database_path, payload.username, payload.password,
        user_agent=request.headers.get("user-agent", ""), ip_address=ip,
    )
    if result is None:
        with _AUTH_LOGIN_LOCK:
            _AUTH_LOGIN_FAILURES.setdefault(ip, []).append(now)
        raise HTTPException(status_code=401, detail="用户名或密码错误")
    user_id, session_token, csrf_token = result
    with _AUTH_LOGIN_LOCK:
        _AUTH_LOGIN_FAILURES.pop(ip, None)
    cookie_options = {"httponly": True, "secure": _auth_cookie_secure(request),
                      "samesite": "lax", "path": "/", "max_age": _AUTH_ABSOLUTE_TIMEOUT}
    response.set_cookie(_AUTH_COOKIE_NAME, session_token, **cookie_options)
    response.set_cookie("comicbox_csrf", csrf_token, httponly=False, **{k:v for k,v in cookie_options.items() if k != "httponly"})
    return {"ok": True, "user_id": user_id, "username": payload.username.strip(),
            "csrf_token": csrf_token}


@app.post("/api/auth/logout")
def auth_logout(request: Request, response: Response):
    token = request.cookies.get(_AUTH_COOKIE_NAME)
    user = _auth_current_user(request)
    if user and not auth_foundation.verify_csrf_token(
        user["csrf_token_hash"], request.headers.get("x-csrf-token") or request.cookies.get("comicbox_csrf")
    ):
        raise HTTPException(status_code=403, detail="CSRF 验证失败")
    auth_foundation.revoke_session(settings.database_path, token)
    response.delete_cookie(_AUTH_COOKIE_NAME, path="/", httponly=True, samesite="lax",
                           secure=_auth_cookie_secure(request))
    response.delete_cookie("comicbox_csrf", path="/", samesite="lax",
                           secure=_auth_cookie_secure(request))
    return {"ok": True}


@app.get("/api/health")
def health():
    try:
        _, cache_state = _cached_library(settings.database_path)
    except Exception:
        cache_state = {"last_scan": 0, "scanning": False, "error": None}
    return {"status": "ok", "service": "comicbox-server", "version": app.version,
            "library_scanning": cache_state["scanning"], "library_last_scan": cache_state["last_scan"]}

@app.get("/api/admin/scan/status")
def admin_scan_status():
    _ensure_library_tables(settings.database_path)
    state = _scan_state_snapshot()
    with sqlite3.connect(str(settings.database_path), timeout=5) as db:
        indexed = db.execute("SELECT COUNT(*) FROM library_cache").fetchone()[0]
        latest = db.execute("SELECT task_id,scan_type,status,started_at,finished_at,total,processed,success,failed,current_file,error,duration_seconds,added,changed,unchanged,removed,errors FROM library_scan_tasks ORDER BY started_at DESC LIMIT 1").fetchone()
    if not state.get("task_id") and latest:
        keys = ("task_id","scan_type","status","started_at","finished_at","total","processed","success","failed","current_file","error","duration_seconds","added","changed","unchanged","removed","errors")
        state.update(dict(zip(keys, latest)))
        state["running"] = state.get("status") == "running"
        state["progress_percent"] = round(state["processed"] * 100 / state["total"], 1) if state["total"] else 0
    return {"ok": True, "task": state, "indexed_count": indexed}


@app.get("/api/admin/scan/errors")
def admin_scan_errors(limit: int = Query(default=100, ge=1, le=500)):
    with sqlite3.connect(str(settings.database_path), timeout=5) as db:
        db.row_factory = sqlite3.Row
        rows = db.execute("SELECT task_id,comic_path,error_type,message,created_at FROM library_scan_errors ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return {"ok": True, "items": [dict(row) for row in rows]}


@app.post("/api/admin/scan/start")
def admin_scan_start(scan_type: str = Query(default="full", pattern="^(full|incremental)$")):
    started = _start_library_refresh(scan_type)
    state = _scan_state_snapshot()
    if not started:
        return {"ok": False, "started": False, "message": "扫描任务正在运行", "task": state}
    return {"ok": True, "started": True, "message": "扫描任务已启动", "task": _scan_state_snapshot()}


@app.post("/api/admin/scan/pause")
def admin_scan_pause():
    global _scan_pause_requested
    with _scan_control:
        if not _scan_state.get("running"):
            raise HTTPException(status_code=409, detail="当前没有正在运行的扫描任务")
        if _scan_state.get("status") == "paused":
            return {"ok": True, "message": "扫描任务已经暂停", "task": _scan_state_snapshot()}
        _scan_pause_requested = True
        _scan_state["status"] = "pausing"
        snapshot = dict(_scan_state)
    _persist_scan_task(snapshot)
    return {"ok": True, "message": "已请求暂停，当前文件处理完成后生效", "task": _scan_state_snapshot()}


@app.post("/api/admin/scan/resume")
def admin_scan_resume():
    global _scan_pause_requested
    with _scan_control:
        if not _scan_state.get("running"):
            raise HTTPException(status_code=409, detail="当前没有可继续的扫描任务")
        if not _scan_pause_requested and _scan_state.get("status") != "paused":
            raise HTTPException(status_code=409, detail="扫描任务当前未暂停")
        _scan_pause_requested = False
        _scan_state["status"] = "running"
        _scan_state["paused"] = False
        snapshot = dict(_scan_state)
        _scan_control.notify_all()
    _persist_scan_task(snapshot)
    return {"ok": True, "message": "扫描任务已继续", "task": _scan_state_snapshot()}


@app.post("/api/admin/scan/cancel")
def admin_scan_cancel():
    global _scan_cancel_requested, _scan_pause_requested
    with _scan_control:
        if not _scan_state.get("running"):
            raise HTTPException(status_code=409, detail="当前没有可取消的扫描任务")
        _scan_cancel_requested = True
        _scan_pause_requested = False
        _scan_control.notify_all()
        _scan_state["status"] = "cancelling"
        snapshot = dict(_scan_state)
    _persist_scan_task(snapshot)
    return {"ok": True, "message": "已请求取消；正在安全结束当前文件处理，现有索引不会被本次未完成扫描覆盖", "task": _scan_state_snapshot()}


@app.get("/api/library")
def library(q: str | None = Query(default=None, max_length=200)):
    root = settings.library_root.resolve()
    if not root.is_dir():
        raise HTTPException(status_code=503, detail="漫画目录不可用")
    items, cache_state = _cached_library(settings.database_path)
    if not items and not cache_state["scanning"]:
        _start_library_refresh()
        cache_state["scanning"] = True
    if q:
        term = q.casefold()
        items = [item for item in items if term in str(item.get("title", "")).casefold()
                 or term in str(item.get("filename", "")).casefold()
                 or term in str(item.get("category", "")).casefold()]
    return {"count": len(items), "items": items, "scanning": cache_state["scanning"],
            "cache_updated_at": cache_state["last_scan"], "scan_error": cache_state["error"]}

@app.post("/api/library/refresh")
def refresh_library():
    started = _start_library_refresh()
    items, cache_state = _cached_library(settings.database_path)
    return {"ok": True, "started": started, "scanning": True, "cached_count": len(items),
            "cache_updated_at": cache_state["last_scan"]}

class LibraryRootUpdate(BaseModel):
    path: str = Field(min_length=1, max_length=1024)


def _runtime_config_path() -> Path:
    return settings.database_path.parent / "comicbox-runtime.json"


def _load_runtime_config() -> None:
    """Load persisted UI-managed settings, keeping the original mounted root as boundary."""
    config_path = _runtime_config_path()
    try:
        data = json.loads(config_path.read_text(encoding="utf-8"))
        mount_root = Path(data.get("library_mount_root") or _CONFIGURED_LIBRARY_MOUNT_ROOT).resolve()
        selected_root = Path(data.get("library_root") or settings.library_root).resolve()
        selected_root.relative_to(mount_root)
        if selected_root.is_dir() and os.access(selected_root, os.R_OK | os.X_OK):
            settings.library_root = selected_root
    except (OSError, ValueError, TypeError, json.JSONDecodeError):
        return


def _save_runtime_library_root(new_root: Path) -> None:
    config_path = _runtime_config_path()
    config_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        current = json.loads(config_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        current = {}
    mount_root = current.get("library_mount_root") or str(_CONFIGURED_LIBRARY_MOUNT_ROOT)
    payload = {"library_mount_root": mount_root, "library_root": str(new_root)}
    temp_path = config_path.with_suffix(".json.tmp")
    temp_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    temp_path.replace(config_path)


def _directory_recursive_stats(start: Path, boundary: Path, max_entries: int = 10000) -> dict:
    """Bounded recursive stats; never follows symlinks or leaves the mounted root."""
    comics = total_bytes = directories = visited = errors = 0
    truncated = False
    stack = [start]
    while stack:
        current = stack.pop()
        try:
            with os.scandir(current) as entries:
                for entry in entries:
                    visited += 1
                    if visited > max_entries:
                        truncated = True
                        stack.clear()
                        break
                    try:
                        if entry.is_symlink():
                            continue
                        if entry.is_dir(follow_symlinks=False):
                            child = Path(entry.path)
                            child.resolve(strict=True).relative_to(boundary)
                            directories += 1
                            stack.append(child)
                        elif entry.is_file(follow_symlinks=False) and Path(entry.name).suffix.lower() in {".cbz", ".cbx"}:
                            stat = entry.stat(follow_symlinks=False)
                            comics += 1
                            total_bytes += stat.st_size
                    except (OSError, ValueError):
                        errors += 1
        except OSError:
            errors += 1
    return {"recursive_comic_count": comics, "archive_bytes": total_bytes,
            "recursive_directory_count": directories, "stats_truncated": truncated,
            "stats_errors": errors, "entries_visited": min(visited, max_entries)}


@app.get("/api/admin/directories")
def admin_directories(path: str | None = Query(default=None, max_length=1024)):
    """List real directories and bounded recursive archive statistics within the Docker mount."""
    mount_root = _CONFIGURED_LIBRARY_MOUNT_ROOT
    candidate = Path(path).expanduser() if path else settings.library_root
    try:
        candidate = candidate.resolve(strict=True)
        candidate.relative_to(mount_root)
    except (OSError, ValueError):
        raise HTTPException(status_code=400, detail="目录不存在，或超出已挂载漫画库范围")
    if not candidate.is_dir() or not os.access(candidate, os.R_OK | os.X_OK):
        raise HTTPException(status_code=503, detail="目录不可访问；请检查存储挂载状态和容器权限")

    directories = []
    comic_count = 0
    direct_bytes = 0
    try:
        for child in candidate.iterdir():
            try:
                if child.is_symlink():
                    continue
                resolved = child.resolve(strict=True)
                resolved.relative_to(mount_root)
                if resolved.is_dir() and os.access(resolved, os.R_OK | os.X_OK):
                    direct_comics = direct_bytes_child = direct_directories = 0
                    for entry in resolved.iterdir():
                        try:
                            if entry.is_symlink():
                                continue
                            if entry.is_file() and entry.suffix.lower() in {".cbz", ".cbx"}:
                                direct_comics += 1
                                direct_bytes_child += entry.stat(follow_symlinks=False).st_size
                            elif entry.is_dir():
                                entry.resolve(strict=True).relative_to(mount_root)
                                direct_directories += 1
                        except (OSError, ValueError):
                            continue
                    recursive = _directory_recursive_stats(resolved, mount_root)
                    directories.append({"name": child.name, "path": str(resolved),
                                        "comic_count": direct_comics,
                                        "directory_count": direct_directories,
                                        "direct_archive_bytes": direct_bytes_child,
                                        **recursive})
                elif resolved.is_file() and child.suffix.lower() in {".cbz", ".cbx"}:
                    comic_count += 1
                    direct_bytes += resolved.stat(follow_symlinks=False).st_size
            except (OSError, ValueError):
                continue
    except OSError as exc:
        raise HTTPException(status_code=503, detail=f"无法读取目录；存储可能未挂载或权限不足：{exc}")

    # Match cached index records to this directory tree. comic_path is stored
    # relative to the active library root; paths outside it are intentionally unindexed.
    indexed_paths = []
    try:
        _ensure_library_tables(settings.database_path)
        with sqlite3.connect(str(settings.database_path), timeout=10) as index_db:
            indexed_paths = [row[0] for row in index_db.execute(
                "SELECT comic_path FROM library_cache"
            ).fetchall()]
    except (sqlite3.Error, OSError):
        indexed_paths = []

    def indexed_count_for(directory: Path) -> int:
        try:
            rel = directory.resolve().relative_to(settings.library_root.resolve()).as_posix()
        except (OSError, ValueError):
            return 0
        prefix = "" if rel == "." else rel.rstrip("/") + "/"
        return sum(1 for item in indexed_paths if item == rel or item.startswith(prefix))

    for item in directories:
        indexed = indexed_count_for(Path(item["path"]))
        item["indexed_comic_count"] = indexed
        item["unindexed_comic_count"] = max(0, item["recursive_comic_count"] - indexed)
        item["index_status"] = (
            "indexed" if item["unindexed_comic_count"] == 0 and not item["stats_truncated"]
            else "partial" if indexed else "not_indexed"
        )

    recursive = _directory_recursive_stats(candidate, mount_root)
    current_indexed = indexed_count_for(candidate)
    current_unindexed = max(0, recursive["recursive_comic_count"] - current_indexed)
    mount = _mount_details(candidate)
    try:
        root_stat = candidate.stat()
        mount_available = True
        device_id = root_stat.st_dev
    except OSError:
        mount_available = False
        device_id = None
    parent = candidate.parent if candidate != mount_root else None
    return {
        "current": str(candidate), "active_root": str(settings.library_root.resolve()),
        "mount_root": str(mount_root), "parent": str(parent) if parent else None,
        "comic_count": comic_count, "direct_archive_bytes": direct_bytes,
        "directory_count": len(directories), "directories": directories,
        **recursive,
        "indexed_comic_count": current_indexed,
        "unindexed_comic_count": current_unindexed,
        "index_status": ("indexed" if current_unindexed == 0 and not recursive["stats_truncated"]
                         else "partial" if current_indexed else "not_indexed"),
        "storage": {"status": "available" if mount_available else "unavailable",
                    "mountpoint": mount.get("mountpoint"),
                    "filesystem": mount.get("filesystem"), "source": mount.get("source"),
                    "device_id": device_id,
                    "container_access": "available" if mount_available else "unavailable",
                    "remote_nas_health": "unknown",
                    "note": "当前仅确认容器内目录可访问；未主动探测 NAS 远端服务健康状态。"},
    }


@app.post("/api/admin/library-root")
def update_library_root(payload: LibraryRootUpdate):
    """Change the active library directory within the existing Docker mount."""
    candidate = Path(payload.path).expanduser()
    if not candidate.is_absolute():
        raise HTTPException(status_code=400, detail="请输入容器内的绝对路径")
    try:
        candidate = candidate.resolve(strict=True)
    except OSError:
        raise HTTPException(status_code=400, detail="目录不存在或无法访问")
    try:
        config_data = json.loads(_runtime_config_path().read_text(encoding="utf-8"))
        mount_root = Path(config_data.get("library_mount_root") or _CONFIGURED_LIBRARY_MOUNT_ROOT).resolve()
    except (OSError, json.JSONDecodeError, AttributeError):
        mount_root = _CONFIGURED_LIBRARY_MOUNT_ROOT
    try:
        candidate.relative_to(mount_root)
    except ValueError:
        raise HTTPException(status_code=400, detail=f"为保护容器安全，只能选择已挂载漫画目录 {mount_root} 内的路径")
    if not candidate.is_dir() or not os.access(candidate, os.R_OK | os.X_OK):
        raise HTTPException(status_code=400, detail="目标不是可读取的目录")
    if _scan_lock.locked():
        raise HTTPException(status_code=409, detail="当前正在扫描，请等待扫描完成后再更改路径")
    try:
        _save_runtime_library_root(candidate)
    except OSError as exc:
        raise HTTPException(status_code=500, detail=f"保存配置失败：{exc}")
    settings.library_root = candidate
    _record_log("WARNING", "system", "library.root.changed",
                f"漫画库根目录已更改为：{candidate}")
    _start_library_refresh()
    return {"ok": True, "library_root": str(candidate), "scan_started": True}


class ProgressUpdate(BaseModel):
    page: int = Field(ge=1, le=100000)


@app.put("/api/comics/{comic_id:path}/progress")
def save_progress(comic_id: str, payload: ProgressUpdate):
    root = settings.library_root.resolve()
    candidate = (root / comic_id).resolve()
    try:
        candidate.relative_to(root)
    except ValueError:
        raise HTTPException(status_code=404, detail="漫画不存在")
    if not candidate.is_file() or candidate.suffix.lower() not in {".cbz", ".cbx"}:
        raise HTTPException(status_code=404, detail="漫画不存在")
    db_path = settings.database_path
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(str(db_path), timeout=10) as db:
        db.execute("""CREATE TABLE IF NOT EXISTS reading_progress (
            path TEXT PRIMARY KEY, page INTEGER NOT NULL DEFAULT 1,
            updated_at REAL NOT NULL)""")
        db.execute("""INSERT INTO reading_progress(path,page,updated_at) VALUES(?,?,?)
            ON CONFLICT(path) DO UPDATE SET page=excluded.page,updated_at=excluded.updated_at""",
            (str(candidate), payload.page, time.time()))
    # Keep the persistent library snapshot in sync without rescanning the NAS.
    try:
        rel = candidate.relative_to(root).as_posix()
        with sqlite3.connect(str(db_path), timeout=5) as db:
            row = db.execute("SELECT payload FROM library_cache WHERE comic_path=?", (rel,)).fetchone()
            if row:
                cached = json.loads(row[0])
                cached["last_page"] = payload.page
                cached["progress_updated"] = time.time()
                db.execute("UPDATE library_cache SET payload=?,updated_at=? WHERE comic_path=?",
                           (json.dumps(cached, ensure_ascii=False), time.time(), rel))
    except (sqlite3.Error, json.JSONDecodeError):
        pass
    return {"ok": True, "page": payload.page}



class MetadataEdit(BaseModel):
    changes: dict

class BatchMetadataEdit(BaseModel):
    comic_ids: list[str] = Field(min_length=1, max_length=100)
    changes: dict
    list_operations: dict = Field(default_factory=dict)

def _resolve_cbx_path(comic_id: str) -> tuple[Path, Path, Path]:
    root = settings.library_root.resolve()
    if not comic_id or "\\" in comic_id:
        raise HTTPException(status_code=400, detail="无效的漫画路径")
    relative = Path(comic_id)
    if relative.is_absolute() or ".." in relative.parts:
        raise HTTPException(status_code=400, detail="无效的漫画路径")
    read_candidate = (root / relative).resolve()
    try:
        read_candidate.relative_to(root)
    except ValueError:
        raise HTTPException(status_code=404, detail="漫画不存在")
    if not read_candidate.is_file() or read_candidate.suffix.lower() != ".cbx":
        raise HTTPException(status_code=400, detail="信息编辑目前只支持 CBX 文件")
    if settings.library_write_root is None:
        raise HTTPException(status_code=503, detail="漫画库当前为只读模式。请配置独立的 COMICBOX_LIBRARY_WRITE_ROOT 写入挂载后再编辑。")
    write_root = settings.library_write_root.resolve()
    write_candidate = (write_root / relative).resolve()
    try:
        write_candidate.relative_to(write_root)
    except ValueError:
        raise HTTPException(status_code=400, detail="写入路径超出允许的漫画库范围")
    if not write_candidate.is_file() or not read_candidate.samefile(write_candidate):
        raise HTTPException(status_code=409, detail="读写挂载未指向同一个漫画文件，已拒绝修改")
    return root, read_candidate, write_candidate

def _sync_library_cache(candidate: Path, root: Path, manifest: dict) -> None:
    _ensure_library_tables(settings.database_path)
    rel = candidate.relative_to(root).as_posix()
    item = inspect_archive(candidate, settings.max_archive_entries, settings.database_path)
    item["id"] = rel
    item["_absolute_path"] = str(candidate)
    classify_comic(item, rel)
    item.pop("_absolute_path", None)
    with sqlite3.connect(str(settings.database_path), timeout=10) as db:
        progress = db.execute("SELECT page,updated_at FROM reading_progress WHERE path=?", (str(candidate),)).fetchone()
        item["last_page"] = int(progress[0]) if progress else 0
        item["progress_updated"] = float(progress[1]) if progress else 0
        st = candidate.stat()
        item["modified_at"] = st.st_mtime
        db.execute("INSERT OR REPLACE INTO library_cache(comic_path,payload,file_mtime,file_size,updated_at) VALUES(?,?,?,?,?)",
                   (rel, json.dumps(item, ensure_ascii=False), st.st_mtime, st.st_size, time.time()))

@app.patch("/api/comics/{comic_id:path}/metadata")
def edit_comic_metadata(comic_id: str, payload: MetadataEdit):
    root, read_candidate, write_candidate = _resolve_cbx_path(comic_id)
    try:
        manifest, backup = update_cbx_manifest(write_candidate, payload.changes, settings.database_path.parent / "cbx-backups", settings.max_archive_entries)
        _sync_library_cache(read_candidate, root, manifest)
        _record_log("INFO", "library", "comic.metadata.updated",
                    f"已更新漫画元数据：{read_candidate.name}")
        return {"ok": True, "comic_id": manifest.get("comic_id"), "metadata": manifest, "backup": Path(backup).name}
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except (OSError, sqlite3.Error) as exc:
        raise HTTPException(status_code=500, detail=f"CBX 保存失败：{exc}") from exc

@app.post("/api/comics/metadata/batch")
def batch_edit_comic_metadata(payload: BatchMetadataEdit):
    try:
        changes = sanitize_changes(payload.changes)
        if set(payload.list_operations) - {"characters", "genres", "tags"} or any(v not in {"add", "remove", "replace"} for v in payload.list_operations.values()):
            raise ValueError("批量标签操作只支持 add、remove 或 replace")
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    results=[]
    for comic_id in dict.fromkeys(payload.comic_ids):
        try:
            root, read_candidate, write_candidate = _resolve_cbx_path(comic_id)
            per_comic_changes = dict(changes)
            if payload.list_operations:
                with zipfile.ZipFile(read_candidate, "r") as archive:
                    current_manifest = json.loads(archive.read("manifest.json").decode("utf-8"))
                for field, operation in payload.list_operations.items():
                    if field not in changes: continue
                    incoming = changes[field]
                    existing = current_manifest.get(field, [])
                    existing = existing if isinstance(existing, list) else []
                    if operation == "add": per_comic_changes[field] = list(dict.fromkeys(existing + incoming))
                    elif operation == "remove": per_comic_changes[field] = [value for value in existing if value not in set(incoming)]
            manifest, backup = update_cbx_manifest(write_candidate, per_comic_changes, settings.database_path.parent / "cbx-backups", settings.max_archive_entries)
            _sync_library_cache(read_candidate, root, manifest)
            results.append({"id": comic_id, "ok": True, "backup": Path(backup).name})
        except Exception as exc:
            detail = exc.detail if isinstance(exc, HTTPException) else str(exc)
            results.append({"id": comic_id, "ok": False, "error": detail})
    succeeded=sum(1 for result in results if result["ok"])
    return {"ok": succeeded == len(results), "total": len(results), "succeeded": succeeded, "failed": len(results)-succeeded, "results": results}


@app.get("/api/folders/{folder:path}/cover")
def folder_cover(folder: str):
    root = settings.library_root.resolve()
    cover = find_folder_cover(root, folder)
    if cover is None:
        raise HTTPException(status_code=404, detail="目录封面不存在")
    mime = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png",
            ".webp": "image/webp", ".gif": "image/gif", ".bmp": "image/bmp"}.get(
                cover.suffix.lower(), "application/octet-stream")
    return Response(content=cover.read_bytes(), media_type=mime,
                    headers={"Cache-Control": "private, max-age=300",
                             "X-Content-Type-Options": "nosniff"})

@app.get("/api/comics/{comic_id:path}/pages/{page_number}")
def comic_page(comic_id: str, page_number: int):
    if page_number < 1:
        raise HTTPException(status_code=404, detail="页码无效")
    try:
        raw, mime = get_page(settings.library_root.resolve(), comic_id,
                             page_number, settings.max_archive_entries)
        return Response(content=raw, media_type=mime,
                        headers={"Cache-Control": "private, max-age=300",
                                 "X-Content-Type-Options": "nosniff"})
    except (FileNotFoundError, IndexError):
        raise HTTPException(status_code=404, detail="页面不存在")
    except (OSError, ValueError, KeyError, zipfile.BadZipFile):
        raise HTTPException(status_code=422, detail="漫画文件损坏或格式不受支持")


@app.get("/api/comics/{comic_id:path}")
def comic_detail(comic_id: str):
    root = settings.library_root.resolve()
    candidate = (root / comic_id).resolve()
    try:
        candidate.relative_to(root)
    except ValueError:
        raise HTTPException(status_code=404, detail="漫画不存在")
    if not candidate.is_file():
        raise HTTPException(status_code=404, detail="漫画不存在")
    try:
        item = inspect_archive(candidate, settings.max_archive_entries, settings.database_path)
        item["id"] = candidate.relative_to(root).as_posix()
        return item
    except (OSError, ValueError, KeyError, zipfile.BadZipFile) as exc:
        raise HTTPException(status_code=422, detail="漫画文件无法解析") from exc


# Serve the bundled web client from the same origin as the API.
WEB_ROOT = Path(__file__).resolve().parent.parent / "web"
if WEB_ROOT.is_dir():
    app.mount("/", StaticFiles(directory=WEB_ROOT, html=True), name="web")
