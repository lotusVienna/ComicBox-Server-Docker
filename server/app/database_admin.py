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

def restore_backup(database_path: Path, source: Path) -> dict:
    # Validate the uploaded database before touching the live database.
    check=sqlite3.connect(f"file:{source}?mode=ro",uri=True,timeout=10)
    try:
        result=check.execute("PRAGMA quick_check").fetchone()[0]
        tables={r[0] for r in check.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    finally: check.close()
    if result!="ok": raise sqlite3.DatabaseError("备份文件完整性检查失败")
    if "library_cache" not in tables: raise sqlite3.DatabaseError("备份文件不是有效的 ComicBox 数据库（缺少 library_cache 表）")
    with _DB_LOCK:
        safety=create_backup(database_path)
        # SQLite backup API updates the live DB safely and includes WAL state.
        src=sqlite3.connect(f"file:{source}?mode=ro",uri=True,timeout=30)
        dst=sqlite3.connect(str(database_path),timeout=30)
        try: src.backup(dst); dst.execute("PRAGMA quick_check")
        finally: dst.close(); src.close()
    return {"safety_backup":safety["name"],"restored":True}
