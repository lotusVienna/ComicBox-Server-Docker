from pathlib import Path
p=Path('/mnt/data/phase42/server/app/main.py')
s=p.read_text()
s=s.replace('_scan_state = {"running": False, "last_scan": 0.0, "error": None}', '''_scan_state_lock = threading.RLock()
_scan_state = {
    "running": False, "last_scan": 0.0, "error": None,
    "task_id": None, "scan_type": None, "status": "idle",
    "started_at": None, "finished_at": None, "total": 0,
    "processed": 0, "success": 0, "failed": 0,
    "current_file": None, "duration_seconds": 0.0,
}''')
s=s.replace('''        db.execute("INSERT OR IGNORE INTO library_cache_state(id,last_scan,scanning,error) VALUES(1,0,0,NULL)")''','''        db.execute("INSERT OR IGNORE INTO library_cache_state(id,last_scan,scanning,error) VALUES(1,0,0,NULL)")
        db.execute("""CREATE TABLE IF NOT EXISTS library_scan_tasks (
            task_id TEXT PRIMARY KEY, scan_type TEXT NOT NULL, status TEXT NOT NULL,
            started_at REAL NOT NULL, finished_at REAL, total INTEGER NOT NULL DEFAULT 0,
            processed INTEGER NOT NULL DEFAULT 0, success INTEGER NOT NULL DEFAULT 0,
            failed INTEGER NOT NULL DEFAULT 0, current_file TEXT, error TEXT,
            duration_seconds REAL NOT NULL DEFAULT 0)""")
        db.execute("CREATE INDEX IF NOT EXISTS idx_library_scan_tasks_started ON library_scan_tasks(started_at DESC)")''')
start=s.index('def _refresh_library_snapshot() -> None:')
end=s.index('\ndef _start_library_refresh()', start)
new='''def _persist_scan_task(state: dict) -> None:
    try:
        with sqlite3.connect(str(settings.database_path), timeout=10) as db:
            db.execute("""INSERT OR REPLACE INTO library_scan_tasks
                (task_id,scan_type,status,started_at,finished_at,total,processed,success,failed,current_file,error,duration_seconds)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
                (state.get("task_id"), state.get("scan_type") or "full", state.get("status") or "idle",
                 state.get("started_at") or time.time(), state.get("finished_at"), int(state.get("total",0)),
                 int(state.get("processed",0)), int(state.get("success",0)), int(state.get("failed",0)),
                 state.get("current_file"), state.get("error"), float(state.get("duration_seconds",0))))
    except sqlite3.Error as exc:
        _record_log("ERROR", "library", "scan.state_persist_failed", f"扫描任务状态保存失败：{exc}")


def _scan_state_snapshot() -> dict:
    with _scan_state_lock:
        result = dict(_scan_state)
    result["progress_percent"] = round(result["processed"] * 100 / result["total"], 1) if result["total"] else (100.0 if result["status"] == "completed" else 0.0)
    return result


def _refresh_library_snapshot() -> None:
    if not _scan_lock.acquire(blocking=False):
        return
    scan_started_at = time.time()
    task_id = datetime.datetime.now(datetime.timezone.utc).strftime("scan-%Y%m%dT%H%M%S-") + str(os.getpid())
    state = {"running": True, "last_scan": _scan_state.get("last_scan", 0.0), "error": None,
             "task_id": task_id, "scan_type": "full", "status": "running", "started_at": scan_started_at,
             "finished_at": None, "total": 0, "processed": 0, "success": 0, "failed": 0,
             "current_file": None, "duration_seconds": 0.0}
    with _scan_state_lock:
        _scan_state.update(state)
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
        now = time.time()
        for path in paths:
            rel = None
            try:
                rel = path.relative_to(root).as_posix()
                with _scan_state_lock:
                    _scan_state["current_file"] = rel
                    _scan_state["processed"] += 1
                st = path.stat()
                cached = old.get(rel)
                if cached and cached[1] == st.st_mtime and cached[2] == st.st_size:
                    item = dict(cached[0])
                else:
                    item = inspect_archive(path, settings.max_archive_entries, settings.database_path)
                    item["id"] = rel
                    item["_absolute_path"] = str(path)
                    classify_comic(item, rel)
                    item.pop("_absolute_path", None)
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
                _record_log("WARNING", "library", "scan.file_failed", f"扫描文件失败：{rel or path.name}；{type(exc).__name__}: {exc}")
            if _scan_state["processed"] % 10 == 0 or _scan_state["processed"] == _scan_state["total"]:
                _persist_scan_task(_scan_state_snapshot())
        items.sort(key=lambda row: natural_key(row[1].get("title", "")))
        with sqlite3.connect(str(settings.database_path), timeout=30) as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("DELETE FROM library_cache")
            for rel, item, mtime, size in items:
                db.execute("INSERT OR REPLACE INTO library_cache(comic_path,payload,file_mtime,file_size,updated_at) VALUES(?,?,?,?,?)",
                           (rel, json.dumps(item, ensure_ascii=False), mtime, size, now))
            db.execute("UPDATE library_cache_state SET last_scan=?,scanning=0,error=NULL WHERE id=1", (now,))
            db.commit()
        duration = round(time.time() - scan_started_at, 2)
        with _scan_state_lock:
            _scan_state.update(running=False, last_scan=now, error=None, status="completed", finished_at=time.time(),
                               current_file=None, duration_seconds=duration)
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
        _scan_lock.release()
'''
s=s[:start]+new+s[end:]
# ensure thread start status update remains guarded and no duplicate scan
# Add API endpoints before library route
needle='''@app.get("/api/library")'''
api='''@app.get("/api/admin/scan/status")
def admin_scan_status():
    _ensure_library_tables(settings.database_path)
    state = _scan_state_snapshot()
    with sqlite3.connect(str(settings.database_path), timeout=5) as db:
        indexed = db.execute("SELECT COUNT(*) FROM library_cache").fetchone()[0]
        latest = db.execute("SELECT task_id,scan_type,status,started_at,finished_at,total,processed,success,failed,current_file,error,duration_seconds FROM library_scan_tasks ORDER BY started_at DESC LIMIT 1").fetchone()
    if not state.get("task_id") and latest:
        keys = ("task_id","scan_type","status","started_at","finished_at","total","processed","success","failed","current_file","error","duration_seconds")
        state.update(dict(zip(keys, latest)))
        state["running"] = state.get("status") == "running"
        state["progress_percent"] = round(state["processed"] * 100 / state["total"], 1) if state["total"] else 0
    return {"ok": True, "task": state, "indexed_count": indexed}


@app.post("/api/admin/scan/start")
def admin_scan_start():
    started = _start_library_refresh()
    state = _scan_state_snapshot()
    if not started:
        return {"ok": False, "started": False, "message": "扫描任务正在运行", "task": state}
    return {"ok": True, "started": True, "message": "扫描任务已启动", "task": _scan_state_snapshot()}


'''
s=s.replace(needle,api+needle)
p.write_text(s)
