"""Safe SQLite backup and restore helpers for ComicBox administration."""
from __future__ import annotations
import re, sqlite3, time
from pathlib import Path
from datetime import datetime, timezone
from threading import RLock

_DB_LOCK = RLock()
_NAME_RE = re.compile(r"^comicbox-\d{8}-\d{6}(?:-\d+)?\.sqlite3$")

def backup_dir(database_path: Path) -> Path:
    path = database_path.parent / "database-backups"
    path.mkdir(parents=True, exist_ok=True)
    return path

def _valid_backup_name(name: str) -> bool:
    return bool(_NAME_RE.fullmatch(name))

def list_backups(database_path: Path) -> list[dict]:
    root = backup_dir(database_path)
    items=[]
    for p in root.iterdir():
        if p.is_file() and _valid_backup_name(p.name):
            st=p.stat(); items.append({"name":p.name,"size_bytes":st.st_size,"created_at":st.st_mtime})
    return sorted(items,key=lambda x:x["created_at"],reverse=True)

def create_backup(database_path: Path) -> dict:
    if not database_path.is_file(): raise FileNotFoundError("数据库文件不存在")
    root=backup_dir(database_path)
    stamp=datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    target=root/f"comicbox-{stamp}.sqlite3"; suffix=1
    while target.exists(): target=root/f"comicbox-{stamp}-{suffix}.sqlite3"; suffix+=1
    temp=target.with_suffix(".sqlite3.tmp")
    with _DB_LOCK:
        try:
            src=sqlite3.connect(f"file:{database_path}?mode=ro",uri=True,timeout=10)
            dst=sqlite3.connect(str(temp),timeout=10)
            try: src.backup(dst); dst.execute("PRAGMA quick_check").fetchone()
            finally: dst.close(); src.close()
            check=sqlite3.connect(f"file:{temp}?mode=ro",uri=True)
            try: result=check.execute("PRAGMA quick_check").fetchone()[0]
            finally: check.close()
            if result!="ok": raise sqlite3.DatabaseError(result)
            temp.replace(target)
        except Exception:
            temp.unlink(missing_ok=True); raise
    return {"name":target.name,"size_bytes":target.stat().st_size,"created_at":target.stat().st_mtime}

def delete_backup(database_path: Path,name: str) -> bool:
    if not _valid_backup_name(name): return False
    target=backup_dir(database_path)/name
    if not target.is_file(): return False
    target.unlink(); return True

def _database_summary(path: Path) -> dict:
    """Return verifiable metadata for a ComicBox SQLite database."""
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=15)
    try:
        integrity = conn.execute("PRAGMA quick_check").fetchone()[0]
        tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if "library_cache" not in tables:
            raise sqlite3.DatabaseError("数据库缺少 library_cache 表")
        comic_count = conn.execute("SELECT COUNT(*) FROM library_cache").fetchone()[0]
        return {
            "integrity": integrity,
            "table_count": len(tables),
            "library_cache_count": comic_count,
            "size_bytes": path.stat().st_size,
        }
    finally:
        conn.close()


def restore_backup(database_path: Path, source: Path, source_name: str | None = None) -> dict:
    """Restore a validated backup, verify the live DB, and roll back on failure."""
    # Validate the uploaded database before touching the live database.
    source_summary = _database_summary(source)
    if source_summary["integrity"] != "ok":
        raise sqlite3.DatabaseError("备份文件完整性检查失败")

    with _DB_LOCK:
        safety = create_backup(database_path)
        safety_path = backup_dir(database_path) / safety["name"]
        before = _database_summary(database_path)
        try:
            src = sqlite3.connect(f"file:{source}?mode=ro", uri=True, timeout=30)
            dst = sqlite3.connect(str(database_path), timeout=30)
            try:
                src.backup(dst)
                check = dst.execute("PRAGMA quick_check").fetchone()[0]
                if check != "ok":
                    raise sqlite3.DatabaseError(f"恢复后完整性检查失败：{check}")
                tables = {row[0] for row in dst.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                if "library_cache" not in tables:
                    raise sqlite3.DatabaseError("恢复后数据库缺少 library_cache 表")
                after_count = dst.execute("SELECT COUNT(*) FROM library_cache").fetchone()[0]
                after_tables = len(tables)
            finally:
                dst.close()
                src.close()

            # Re-open the actual live path read-only and verify what is now on disk.
            after = _database_summary(database_path)
            if after["integrity"] != "ok":
                raise sqlite3.DatabaseError("恢复后数据库文件复检失败")
            if after["library_cache_count"] != source_summary["library_cache_count"]:
                raise sqlite3.DatabaseError("恢复后记录数量与上传备份不一致")
            return {
                "restored": True,
                "source_name": Path(source_name or source.name).name,
                "safety_backup": safety["name"],
                "integrity_check": "ok",
                "schema_check": "ok",
                "restored_size_bytes": after["size_bytes"],
                "table_count": after_tables,
                "library_cache_count": after_count,
                "before_library_cache_count": before["library_cache_count"],
                "source_library_cache_count": source_summary["library_cache_count"],
                "verified_at": time.time(),
            }
        except Exception as restore_error:
            # Restore the pre-operation safety backup if any post-write step failed.
            try:
                rollback_src = sqlite3.connect(f"file:{safety_path}?mode=ro", uri=True, timeout=30)
                rollback_dst = sqlite3.connect(str(database_path), timeout=30)
                try:
                    rollback_src.backup(rollback_dst)
                    rollback_check = rollback_dst.execute("PRAGMA quick_check").fetchone()[0]
                    if rollback_check != "ok":
                        raise sqlite3.DatabaseError(f"回滚后完整性检查失败：{rollback_check}")
                finally:
                    rollback_dst.close()
                    rollback_src.close()
            except Exception as rollback_error:
                raise sqlite3.DatabaseError(
                    f"恢复失败，且自动回滚失败；安全备份保留为 {safety['name']}；"
                    f"恢复错误：{type(restore_error).__name__}；回滚错误：{type(rollback_error).__name__}"
                ) from rollback_error
            raise sqlite3.DatabaseError(
                f"恢复验证失败，已自动回滚至恢复前数据库；安全备份：{safety['name']}；"
                f"原因：{type(restore_error).__name__}"
            ) from restore_error
