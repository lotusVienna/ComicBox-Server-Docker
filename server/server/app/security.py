"""Encrypted GTB credential storage for CB Server."""
from __future__ import annotations
import base64, hashlib, hmac, json, os, secrets, sqlite3, time
from pathlib import Path
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

DB_PATH = Path(os.environ.get("COMICBOX_DATABASE_PATH", "/data/comicbox-server.sqlite3"))
SECURITY_DIR = DB_PATH.parent / "security"
KEY_PATH = SECURITY_DIR / "gtb-token.key"

def _connect():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(DB_PATH, timeout=15)
    c.execute("""CREATE TABLE IF NOT EXISTS gtb_connection (
        id INTEGER PRIMARY KEY CHECK(id=1), base_url TEXT NOT NULL,
        encrypted_token BLOB NOT NULL, encryption_version INTEGER NOT NULL DEFAULT 1,
        connected_at REAL, last_checked_at REAL, connection_status TEXT NOT NULL DEFAULT 'unpaired')""")
    c.commit()
    return c

def _ensure_key():
    SECURITY_DIR.mkdir(parents=True, exist_ok=True)
    if not KEY_PATH.exists():
        fd = os.open(KEY_PATH, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        try:
            os.write(fd, secrets.token_bytes(32))
            os.fsync(fd)
        finally: os.close(fd)
    os.chmod(KEY_PATH, 0o600)
    key = KEY_PATH.read_bytes()
    if len(key) != 32:
        raise RuntimeError("CB Server GTB encryption key is invalid; restore the matching key backup.")

def _key() -> bytes:
    _ensure_key()
    return KEY_PATH.read_bytes()

def encrypt_gtb_token(token: str) -> bytes:
    nonce = secrets.token_bytes(12)
    ciphertext = AESGCM(_key()).encrypt(nonce, token.encode(), b"comicbox-gtb-token-v1")
    return nonce + ciphertext

def decrypt_gtb_token(blob: bytes) -> str:
    return AESGCM(_key()).decrypt(blob[:12], blob[12:], b"comicbox-gtb-token-v1").decode()

def save_gtb_connection(url: str, token: str):
    if len(token) < 32: raise ValueError("GTB Token 至少需要 32 个字符")
    c = _connect()
    c.execute("""INSERT INTO gtb_connection(id,base_url,encrypted_token,connected_at,last_checked_at,connection_status)
        VALUES(1,?,?,NULL,?,'connected')
        ON CONFLICT(id) DO UPDATE SET base_url=excluded.base_url, encrypted_token=excluded.encrypted_token,
        connected_at=excluded.connected_at,last_checked_at=excluded.last_checked_at,connection_status='connected'""",
        (url.rstrip("/"), encrypt_gtb_token(token), time.time()))
    c.commit(); c.close()

def get_gtb_connection():
    c = _connect()
    row = c.execute("SELECT base_url,encrypted_token,connected_at,last_checked_at,connection_status FROM gtb_connection WHERE id=1").fetchone()
    c.close()
    if not row: return None
    return {"base_url":row[0], "token":decrypt_gtb_token(row[1]), "connected_at":row[2],
            "last_checked_at":row[3], "status":row[4]}

def clear_gtb_connection():
    c = _connect(); c.execute("DELETE FROM gtb_connection WHERE id=1"); c.commit(); c.close()
