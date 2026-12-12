from __future__ import annotations

import hashlib
import sqlite3
import uuid
from pathlib import Path


def _connect(database_path: Path) -> sqlite3.Connection:
    database_path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(database_path, timeout=15)
    connection.execute("""
        CREATE TABLE IF NOT EXISTS comic_identity (
            fingerprint TEXT PRIMARY KEY,
            comic_uuid TEXT NOT NULL UNIQUE,
            first_seen_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            last_path TEXT NOT NULL,
            file_size INTEGER NOT NULL,
            mtime_ns INTEGER NOT NULL
        )
    """)
    columns = {
        row[1] for row in connection.execute("PRAGMA table_info(comic_identity)")
    }
    if "file_size" not in columns:
        connection.execute(
            "ALTER TABLE comic_identity ADD COLUMN file_size INTEGER NOT NULL DEFAULT -1"
        )
    if "mtime_ns" not in columns:
        connection.execute(
            "ALTER TABLE comic_identity ADD COLUMN mtime_ns INTEGER NOT NULL DEFAULT -1"
        )
    connection.execute(
        "CREATE INDEX IF NOT EXISTS idx_comic_identity_last_path "
        "ON comic_identity(last_path)"
    )
    return connection


def _fingerprint(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def resolve_comic_uuid(
    path: Path,
    database_path: Path,
    embedded_uuid: str | None = None,
) -> str:
    """Return a persistent UUID; CBX embedded UUIDs take precedence."""
    stat = path.stat()
    normalized_embedded = None
    if embedded_uuid:
        try:
            normalized_embedded = str(uuid.UUID(str(embedded_uuid)))
        except (ValueError, TypeError, AttributeError):
            normalized_embedded = None

    with _connect(database_path) as connection:
        # Fast path: unchanged file at the same path avoids re-hashing large archives.
        row = connection.execute(
            """
            SELECT comic_uuid FROM comic_identity
            WHERE last_path = ? AND file_size = ? AND mtime_ns = ?
            """,
            (path.as_posix(), stat.st_size, stat.st_mtime_ns),
        ).fetchone()
        if row:
            return row[0]

        fingerprint = _fingerprint(path)
        # A CBX manifest edit changes the archive fingerprint while its embedded
        # comic_id remains authoritative. Refresh that identity row in place.
        if normalized_embedded:
            embedded_row = connection.execute(
                "SELECT fingerprint FROM comic_identity WHERE comic_uuid = ?",
                (normalized_embedded,),
            ).fetchone()
            if embedded_row:
                collision = connection.execute(
                    "SELECT comic_uuid FROM comic_identity WHERE fingerprint = ?",
                    (fingerprint,),
                ).fetchone()
                if collision and collision[0] != normalized_embedded:
                    raise ValueError("CBX 文件指纹已关联到其他漫画身份")
                connection.execute(
                    "UPDATE comic_identity SET fingerprint=?,last_path=?,file_size=?,mtime_ns=? WHERE comic_uuid=?",
                    (fingerprint, path.as_posix(), stat.st_size, stat.st_mtime_ns, normalized_embedded),
                )
                return normalized_embedded
        row = connection.execute(
            "SELECT comic_uuid FROM comic_identity WHERE fingerprint = ?",
            (fingerprint,),
        ).fetchone()

        if row:
            stable_uuid = row[0]
            # Keep the existing identity across a rename or move.
            connection.execute(
                """
                UPDATE comic_identity
                SET last_path = ?, file_size = ?, mtime_ns = ?
                WHERE fingerprint = ?
                """,
                (path.as_posix(), stat.st_size, stat.st_mtime_ns, fingerprint),
            )
            return stable_uuid

        stable_uuid = normalized_embedded or str(uuid.uuid4())
        connection.execute(
            """
            INSERT INTO comic_identity(
                fingerprint, comic_uuid, last_path, file_size, mtime_ns
            ) VALUES (?, ?, ?, ?, ?)
            """,
            (fingerprint, stable_uuid, path.as_posix(), stat.st_size, stat.st_mtime_ns),
        )
        return stable_uuid
