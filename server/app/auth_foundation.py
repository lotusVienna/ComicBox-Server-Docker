"""ComicBox authentication foundation: schema migrations and password primitives.

This module deliberately does not enforce authentication on HTTP routes yet.
That is introduced in a later, separately tested rollout phase.
"""
from __future__ import annotations

import re
import secrets
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

AUTH_SCHEMA_VERSION = 1
USERNAME_RE = re.compile(r"^[A-Za-z0-9_.-]{3,32}$")
PASSWORD_MIN_LENGTH = 12
PASSWORD_MAX_LENGTH = 128

_password_hasher = PasswordHasher(
    time_cost=3,
    memory_cost=65536,
    parallelism=2,
    hash_len=32,
    salt_len=16,
    type=Type.ID,
)


def normalize_username(username: str) -> str:
    value = str(username or "").strip()
    if not USERNAME_RE.fullmatch(value):
        raise ValueError("用户名必须为 3–32 位，只能包含英文字母、数字、点、下划线和连字符")
    return value


def validate_password(password: str) -> None:
    if not isinstance(password, str):
        raise ValueError("密码格式无效")
    if len(password) < PASSWORD_MIN_LENGTH:
        raise ValueError(f"密码至少需要 {PASSWORD_MIN_LENGTH} 个字符")
    if len(password) > PASSWORD_MAX_LENGTH:
        raise ValueError(f"密码不能超过 {PASSWORD_MAX_LENGTH} 个字符")
    if "\x00" in password:
        raise ValueError("密码不能包含空字符")
    if len(password.encode("utf-8")) > 1024:
        raise ValueError("密码编码长度超过限制")


def hash_password(password: str) -> str:
    validate_password(password)
    return _password_hasher.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    try:
        return _password_hasher.verify(password_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError, TypeError):
        return False


@contextmanager
def _connect(database_path: Path) -> Iterator[sqlite3.Connection]:
    database_path = Path(database_path)
    database_path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(str(database_path), timeout=15)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys=ON")
    connection.execute("PRAGMA busy_timeout=15000")
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def migrate_auth_schema(database_path: Path) -> dict[str, Any]:
    """Apply idempotent authentication schema migration in one transaction."""
    with _connect(Path(database_path)) as db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("""
            CREATE TABLE IF NOT EXISTS comicbox_schema_migrations (
                version INTEGER PRIMARY KEY,
                name TEXT NOT NULL,
                applied_at REAL NOT NULL
            )
        """)
        db.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL COLLATE NOCASE UNIQUE,
                password_hash TEXT NOT NULL,
                role TEXT NOT NULL DEFAULT 'user'
                    CHECK(role IN ('administrator', 'user')),
                is_active INTEGER NOT NULL DEFAULT 1 CHECK(is_active IN (0, 1)),
                must_change_password INTEGER NOT NULL DEFAULT 0
                    CHECK(must_change_password IN (0, 1)),
                created_at REAL NOT NULL,
                updated_at REAL NOT NULL,
                last_login_at REAL,
                password_changed_at REAL NOT NULL
            )
        """)
        db.execute("""
            CREATE TABLE IF NOT EXISTS user_sessions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                token_hash TEXT NOT NULL UNIQUE,
                csrf_token_hash TEXT NOT NULL,
                created_at REAL NOT NULL,
                last_seen_at REAL NOT NULL,
                expires_at REAL NOT NULL,
                revoked_at REAL,
                user_agent TEXT,
                ip_address TEXT
            )
        """)
        db.execute("""
            CREATE TABLE IF NOT EXISTS auth_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
                username_attempted TEXT,
                event_type TEXT NOT NULL,
                ip_address TEXT,
                user_agent TEXT,
                created_at REAL NOT NULL,
                details TEXT
            )
        """)
        db.execute("CREATE INDEX IF NOT EXISTS idx_user_sessions_user_id ON user_sessions(user_id)")
        db.execute("CREATE INDEX IF NOT EXISTS idx_user_sessions_expires_at ON user_sessions(expires_at)")
        db.execute("CREATE INDEX IF NOT EXISTS idx_auth_logs_created_at ON auth_logs(created_at DESC)")
        db.execute("CREATE INDEX IF NOT EXISTS idx_auth_logs_user_id ON auth_logs(user_id)")
        db.execute(
            "INSERT OR IGNORE INTO comicbox_schema_migrations(version,name,applied_at) VALUES(?,?,?)",
            (AUTH_SCHEMA_VERSION, "authentication_foundation", time.time()),
        )
        row = db.execute("SELECT version,name,applied_at FROM comicbox_schema_migrations WHERE version=?",
                         (AUTH_SCHEMA_VERSION,)).fetchone()
        return {"version": int(row["version"]), "name": row["name"],
                "applied_at": float(row["applied_at"])}


def get_auth_status(database_path: Path) -> dict[str, Any]:
    path = Path(database_path)
    if not path.exists():
        return {"database_exists": False, "schema_ready": False, "administrator_exists": False,
                "user_count": 0, "session_count": 0}
    with _connect(path) as db:
        tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        required = {"comicbox_schema_migrations", "users", "user_sessions", "auth_logs"}
        if not required.issubset(tables):
            return {"database_exists": True, "schema_ready": False, "administrator_exists": False,
                    "user_count": 0, "session_count": 0}
        version = db.execute("SELECT COALESCE(MAX(version),0) FROM comicbox_schema_migrations").fetchone()[0]
        user_count = db.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        admin_count = db.execute("SELECT COUNT(*) FROM users WHERE role='administrator' AND is_active=1").fetchone()[0]
        session_count = db.execute("SELECT COUNT(*) FROM user_sessions WHERE revoked_at IS NULL AND expires_at>?",
                                   (time.time(),)).fetchone()[0]
        return {"database_exists": True, "schema_ready": int(version) >= AUTH_SCHEMA_VERSION,
                "schema_version": int(version), "administrator_exists": admin_count > 0,
                "user_count": int(user_count), "active_session_count": int(session_count)}


def create_initial_administrator(database_path: Path, username: str, password: str) -> int:
    """Create the first administrator exactly once; safe against concurrent calls."""
    username = normalize_username(username)
    password_hash = hash_password(password)
    now = time.time()
    with _connect(Path(database_path)) as db:
        db.execute("BEGIN IMMEDIATE")
        admin_count = db.execute("SELECT COUNT(*) FROM users WHERE role='administrator'").fetchone()[0]
        if admin_count:
            raise RuntimeError("管理员账号已经存在；不能重复初始化")
        cursor = db.execute("""
            INSERT INTO users(username,password_hash,role,is_active,must_change_password,
                              created_at,updated_at,password_changed_at)
            VALUES(?,?,'administrator',1,0,?,?,?)
        """, (username, password_hash, now, now, now))
        user_id = int(cursor.lastrowid)
        db.execute("INSERT INTO auth_logs(user_id,username_attempted,event_type,created_at,details) VALUES(?,?,?,?,?)",
                   (user_id, username, "administrator_created", now, "Initial administrator created via CLI"))
        return user_id


def reset_user_password(database_path: Path, username: str, new_password: str) -> int:
    username = normalize_username(username)
    password_hash = hash_password(new_password)
    now = time.time()
    with _connect(Path(database_path)) as db:
        db.execute("BEGIN IMMEDIATE")
        user = db.execute("SELECT id FROM users WHERE username=? COLLATE NOCASE", (username,)).fetchone()
        if user is None:
            raise LookupError("指定账号不存在")
        user_id = int(user["id"])
        db.execute("""UPDATE users SET password_hash=?,updated_at=?,password_changed_at=?,
                      must_change_password=0 WHERE id=?""", (password_hash, now, now, user_id))
        db.execute("UPDATE user_sessions SET revoked_at=? WHERE user_id=? AND revoked_at IS NULL",
                   (now, user_id))
        db.execute("INSERT INTO auth_logs(user_id,username_attempted,event_type,created_at,details) VALUES(?,?,?,?,?)",
                   (user_id, username, "password_reset_cli", now, "Password reset via CLI; all sessions revoked"))
        return user_id


def _token_hash(token: str) -> str:
    import hashlib
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def create_session_record(database_path: Path, user_id: int, *, lifetime_seconds: int = 604800,
                           user_agent: str | None = None, ip_address: str | None = None) -> tuple[str, str]:
    """Foundation helper for later Session middleware; returns raw token once."""
    token = secrets.token_urlsafe(32)
    csrf_token = secrets.token_urlsafe(32)
    now = time.time()
    with _connect(Path(database_path)) as db:
        db.execute("""INSERT INTO user_sessions(user_id,token_hash,csrf_token_hash,created_at,last_seen_at,
                      expires_at,user_agent,ip_address) VALUES(?,?,?,?,?,?,?,?)""",
                   (user_id, _token_hash(token), _token_hash(csrf_token), now, now,
                    now + lifetime_seconds, (user_agent or "")[:512], (ip_address or "")[:64]))
    # Return raw values only to the caller; neither raw value is persisted.
    return token, csrf_token


def authenticate_user(database_path: Path, username: str, password: str, *,
                     user_agent: str | None = None, ip_address: str | None = None) -> tuple[int, str, str] | None:
    """Verify an active account and create a server-side session."""
    username_value = str(username or "").strip()[:128]
    now = time.time()
    with _connect(Path(database_path)) as db:
        user = db.execute(
            "SELECT id,username,password_hash,role,is_active FROM users WHERE username=? COLLATE NOCASE",
            (username_value,),
        ).fetchone() if username_value else None
        valid = bool(user and int(user["is_active"]) == 1 and verify_password(user["password_hash"], password))
        if not valid:
            db.execute("INSERT INTO auth_logs(username_attempted,event_type,ip_address,user_agent,created_at,details) VALUES(?,?,?,?,?,?)",
                       (username_value[:32] or None, "login_failed", (ip_address or "")[:64],
                        (user_agent or "")[:512], now, "Invalid credentials or inactive account"))
            return None
        token = secrets.token_urlsafe(32)
        csrf_token = secrets.token_urlsafe(32)
        db.execute("INSERT INTO user_sessions(user_id,token_hash,csrf_token_hash,created_at,last_seen_at,expires_at,user_agent,ip_address) VALUES(?,?,?,?,?,?,?,?)",
                   (user["id"], _token_hash(token), _token_hash(csrf_token), now, now, now + 604800,
                    (user_agent or "")[:512], (ip_address or "")[:64]))
        db.execute("UPDATE users SET last_login_at=?,updated_at=? WHERE id=?", (now, now, user["id"]))
        db.execute("INSERT INTO auth_logs(user_id,username_attempted,event_type,ip_address,user_agent,created_at,details) VALUES(?,?,?,?,?,?,?)",
                   (user["id"], user["username"], "login_success", (ip_address or "")[:64],
                    (user_agent or "")[:512], now, "Session created"))
        return int(user["id"]), token, csrf_token


def get_session_user(database_path: Path, token: str | None, *, idle_timeout_seconds: int = 1800) -> dict[str, Any] | None:
    if not token or len(token) > 256:
        return None
    now = time.time()
    with _connect(Path(database_path)) as db:
        row = db.execute("""SELECT s.id AS session_id,s.user_id,s.csrf_token_hash,s.last_seen_at,s.expires_at,
                           u.username,u.role,u.is_active,u.must_change_password
                           FROM user_sessions s JOIN users u ON u.id=s.user_id
                           WHERE s.token_hash=? AND s.revoked_at IS NULL""", (_token_hash(token),)).fetchone()
        if row is None:
            return None
        if not row["is_active"] or now >= row["expires_at"] or now - row["last_seen_at"] > idle_timeout_seconds:
            db.execute("UPDATE user_sessions SET revoked_at=? WHERE id=? AND revoked_at IS NULL", (now, row["session_id"]))
            return None
        db.execute("UPDATE user_sessions SET last_seen_at=? WHERE id=?", (now, row["session_id"]))
        return {"session_id": int(row["session_id"]), "user_id": int(row["user_id"]),
                "username": row["username"], "role": row["role"],
                "must_change_password": bool(row["must_change_password"]),
                "csrf_token_hash": row["csrf_token_hash"]}


def verify_csrf_token(expected_hash: str, csrf_token: str | None) -> bool:
    import hmac
    return bool(csrf_token and len(csrf_token) <= 256 and
                hmac.compare_digest(expected_hash, _token_hash(csrf_token)))


def revoke_session(database_path: Path, token: str | None) -> bool:
    if not token:
        return False
    now = time.time()
    with _connect(Path(database_path)) as db:
        cursor = db.execute("UPDATE user_sessions SET revoked_at=? WHERE token_hash=? AND revoked_at IS NULL",
                            (now, _token_hash(token)))
        if cursor.rowcount:
            row = db.execute("SELECT user_id FROM user_sessions WHERE token_hash=?", (_token_hash(token),)).fetchone()
            db.execute("INSERT INTO auth_logs(user_id,event_type,created_at,details) VALUES(?,?,?,?)",
                       (row["user_id"] if row else None, "logout", now, "Session revoked by user"))
        return cursor.rowcount > 0
