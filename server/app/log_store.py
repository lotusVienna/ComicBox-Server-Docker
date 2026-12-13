from __future__ import annotations

import sqlite3
import time
from pathlib import Path
from typing import Any

LOG_RETENTION_DAYS = 90
LOG_MAX_ROWS = 20000

def _connect(db_path: Path):
    db_path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(str(db_path), timeout=10)
    db.row_factory = sqlite3.Row
    return db

def ensure_log_table(db_path: Path) -> None:
    with _connect(db_path) as db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS system_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at REAL NOT NULL,
                level TEXT NOT NULL,
                category TEXT NOT NULL,
                event TEXT NOT NULL,
                message TEXT NOT NULL,
                source TEXT NOT NULL DEFAULT 'comicbox'
            )
        """)
        db.execute("CREATE INDEX IF NOT EXISTS idx_system_logs_created ON system_logs(created_at DESC)")
        db.execute("CREATE INDEX IF NOT EXISTS idx_system_logs_level ON system_logs(level)")
        db.execute("CREATE INDEX IF NOT EXISTS idx_system_logs_category ON system_logs(category)")

def write_log(db_path: Path, level: str, category: str, event: str,
              message: str, source: str = "comicbox") -> int:
    ensure_log_table(db_path)
    now = time.time()
    allowed = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}
    level = str(level).upper()
    if level not in allowed:
        level = "INFO"
    # Log fields are deliberately plain text; callers must never pass secrets.
    with _connect(db_path) as db:
        cursor = db.execute(
            "INSERT INTO system_logs(created_at,level,category,event,message,source) VALUES(?,?,?,?,?,?)",
            (now, level, str(category)[:48], str(event)[:80], str(message)[:2000], str(source)[:80]),
        )
        # Bound storage even if the application runs continuously.
        if int(now) % 100 < 2:
            cutoff = now - LOG_RETENTION_DAYS * 86400
            db.execute("DELETE FROM system_logs WHERE created_at < ?", (cutoff,))
            db.execute("""
                DELETE FROM system_logs WHERE id NOT IN
                (SELECT id FROM system_logs ORDER BY created_at DESC, id DESC LIMIT ?)
            """, (LOG_MAX_ROWS,))
        return int(cursor.lastrowid)

def query_logs(db_path: Path, *, level: str | None = None,
               category: str | None = None, q: str | None = None,
               start: float | None = None, end: float | None = None,
               page: int = 1, page_size: int = 50) -> dict[str, Any]:
    ensure_log_table(db_path)
    clauses: list[str] = []
    values: list[Any] = []
    if level and level.upper() in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}:
        clauses.append("level = ?"); values.append(level.upper())
    if category:
        clauses.append("category = ?"); values.append(category[:48])
    if q:
        clauses.append("(message LIKE ? OR event LIKE ? OR source LIKE ?)")
        term = f"%{q[:200]}%"
        values.extend([term, term, term])
    if start is not None:
        clauses.append("created_at >= ?"); values.append(start)
    if end is not None:
        clauses.append("created_at <= ?"); values.append(end)
    where = " WHERE " + " AND ".join(clauses) if clauses else ""
    offset = (page - 1) * page_size
    with _connect(db_path) as db:
        total = int(db.execute("SELECT COUNT(*) FROM system_logs" + where, values).fetchone()[0])
        rows = db.execute(
            "SELECT id,created_at,level,category,event,message,source FROM system_logs" +
            where + " ORDER BY created_at DESC,id DESC LIMIT ? OFFSET ?",
            [*values, page_size, offset],
        ).fetchall()
        counts = {row["level"]: int(row["n"]) for row in db.execute(
            "SELECT level,COUNT(*) AS n FROM system_logs GROUP BY level"
        ).fetchall()}
        categories = [row[0] for row in db.execute(
            "SELECT DISTINCT category FROM system_logs ORDER BY category"
        ).fetchall()]
    return {
        "items": [dict(row) for row in rows],
        "total": total,
        "page": page,
        "page_size": page_size,
        "pages": max(1, (total + page_size - 1) // page_size),
        "counts": counts,
        "categories": categories,
    }

def export_logs(db_path: Path, *, level: str | None = None,
                category: str | None = None, q: str | None = None,
                start: float | None = None, end: float | None = None) -> list[dict[str, Any]]:
    # Export is intentionally capped to avoid unbounded memory use.
    result = query_logs(db_path, level=level, category=category, q=q,
                        start=start, end=end, page=1, page_size=10000)
    return result["items"]

def prune_logs(db_path: Path, older_than_days: int = 90) -> int:
    ensure_log_table(db_path)
    cutoff = time.time() - older_than_days * 86400
    with _connect(db_path) as db:
        cursor = db.execute("DELETE FROM system_logs WHERE created_at < ?", (cutoff,))
        return int(cursor.rowcount)
