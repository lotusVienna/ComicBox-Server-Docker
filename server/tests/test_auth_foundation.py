import sqlite3
from pathlib import Path

import pytest

from app import auth_foundation as auth


def test_auth_migration_is_idempotent_and_preserves_existing_tables(tmp_path):
    db_path = tmp_path / "comicbox.sqlite3"
    with sqlite3.connect(db_path) as db:
        db.execute("CREATE TABLE library_cache (comic_path TEXT PRIMARY KEY, payload TEXT)")
        db.execute("INSERT INTO library_cache VALUES ('existing.cbz', '{}')")

    first = auth.migrate_auth_schema(db_path)
    second = auth.migrate_auth_schema(db_path)

    assert first["version"] == second["version"] == auth.AUTH_SCHEMA_VERSION
    with sqlite3.connect(db_path) as db:
        assert db.execute("SELECT comic_path FROM library_cache").fetchone()[0] == "existing.cbz"
        tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"users", "user_sessions", "auth_logs", "comicbox_schema_migrations"}.issubset(tables)
    assert auth.get_auth_status(db_path)["schema_ready"] is True


def test_password_hash_uses_argon2id_and_verifies(tmp_path):
    hashed = auth.hash_password("correct-horse-battery")
    assert hashed.startswith("$argon2id$")
    assert auth.verify_password(hashed, "correct-horse-battery") is True
    assert auth.verify_password(hashed, "wrong-password-123") is False


@pytest.mark.parametrize("password", ["short", "x" * 129, "contains\x00null-value"])
def test_password_policy_rejects_invalid_passwords(password):
    with pytest.raises(ValueError):
        auth.hash_password(password)


def test_initial_admin_can_only_be_created_once(tmp_path):
    db_path = tmp_path / "comicbox.sqlite3"
    auth.migrate_auth_schema(db_path)
    user_id = auth.create_initial_administrator(db_path, "Admin", "correct-horse-battery")
    assert user_id == 1
    status = auth.get_auth_status(db_path)
    assert status["administrator_exists"] is True
    assert status["user_count"] == 1
    with pytest.raises(RuntimeError, match="管理员账号已经存在"):
        auth.create_initial_administrator(db_path, "AnotherAdmin", "another-correct-password")


def test_username_validation_and_case_insensitive_uniqueness(tmp_path):
    db_path = tmp_path / "comicbox.sqlite3"
    auth.migrate_auth_schema(db_path)
    auth.create_initial_administrator(db_path, "ComicAdmin", "correct-horse-battery")
    with pytest.raises(RuntimeError):
        auth.create_initial_administrator(db_path, "comicadmin", "another-correct-password")
    with pytest.raises(ValueError):
        auth.normalize_username("bad username")


def test_cli_password_reset_revokes_all_sessions_and_writes_audit_log(tmp_path):
    db_path = tmp_path / "comicbox.sqlite3"
    auth.migrate_auth_schema(db_path)
    user_id = auth.create_initial_administrator(db_path, "admin", "correct-horse-battery")
    auth.create_session_record(db_path, user_id)
    auth.create_session_record(db_path, user_id)

    auth.reset_user_password(db_path, "admin", "a-new-strong-password")

    with sqlite3.connect(db_path) as db:
        sessions = db.execute("SELECT revoked_at FROM user_sessions WHERE user_id=?", (user_id,)).fetchall()
        user = db.execute("SELECT password_hash FROM users WHERE id=?", (user_id,)).fetchone()
        event = db.execute("SELECT event_type FROM auth_logs ORDER BY id DESC LIMIT 1").fetchone()[0]
    assert len(sessions) == 2 and all(row[0] is not None for row in sessions)
    assert auth.verify_password(user[0], "a-new-strong-password")
    assert event == "password_reset_cli"


def test_auth_status_does_not_create_missing_database(tmp_path):
    db_path = tmp_path / "not-created.sqlite3"
    status = auth.get_auth_status(db_path)
    assert status["database_exists"] is False
    assert not db_path.exists()


def test_create_admin_requires_migration(tmp_path):
    db_path = tmp_path / "empty.sqlite3"
    with pytest.raises(sqlite3.OperationalError):
        auth.create_initial_administrator(db_path, "admin", "correct-horse-battery")


def test_session_record_persists_only_token_hashes(tmp_path):
    db_path = tmp_path / "comicbox.sqlite3"
    auth.migrate_auth_schema(db_path)
    user_id = auth.create_initial_administrator(db_path, "admin", "correct-horse-battery")
    raw_session, raw_csrf = auth.create_session_record(db_path, user_id)
    assert raw_session and raw_csrf and raw_session != raw_csrf
    with sqlite3.connect(db_path) as db:
        token_hash, csrf_hash = db.execute(
            "SELECT token_hash,csrf_token_hash FROM user_sessions WHERE user_id=?", (user_id,)
        ).fetchone()
    assert raw_session not in (token_hash, csrf_hash)
    assert raw_csrf not in (token_hash, csrf_hash)
    assert len(token_hash) == 64 and len(csrf_hash) == 64
