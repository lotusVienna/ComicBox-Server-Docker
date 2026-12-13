import sqlite3
from pathlib import Path

from app import database_admin


def make_db(path: Path, value: str):
    path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(path) as db:
        db.execute('CREATE TABLE IF NOT EXISTS library_cache (value TEXT)')
        db.execute('DELETE FROM library_cache')
        db.execute('INSERT INTO library_cache(value) VALUES (?)', (value,))


def read_value(path: Path):
    with sqlite3.connect(path) as db:
        return db.execute('SELECT value FROM library_cache').fetchone()[0]


def test_create_backup_is_consistent_and_listed(tmp_path):
    db = tmp_path / 'data' / 'comicbox.sqlite3'
    make_db(db, 'before')
    backup = database_admin.create_backup(db)
    target = tmp_path / 'data' / 'database-backups' / backup['name']
    assert target.is_file()
    assert read_value(target) == 'before'
    assert database_admin.list_backups(db)[0]['name'] == backup['name']


def test_restore_creates_safety_backup_and_replaces_data(tmp_path):
    db = tmp_path / 'data' / 'comicbox.sqlite3'
    uploaded = tmp_path / 'uploaded.sqlite3'
    make_db(db, 'current')
    make_db(uploaded, 'restored')
    result = database_admin.restore_backup(db, uploaded)
    assert result['restored'] is True
    assert result['integrity_check'] == 'ok'
    assert result['schema_check'] == 'ok'
    assert result['library_cache_count'] == 1
    assert result['source_library_cache_count'] == 1
    assert result['restored_size_bytes'] == db.stat().st_size
    assert read_value(db) == 'restored'
    assert (tmp_path / 'data' / 'database-backups' / result['safety_backup']).is_file()


def test_restore_rejects_invalid_database_without_touching_live_db(tmp_path):
    db = tmp_path / 'data' / 'comicbox.sqlite3'
    invalid = tmp_path / 'invalid.sqlite3'
    make_db(db, 'keep')
    invalid.write_bytes(b'not a sqlite database')
    try:
        database_admin.restore_backup(db, invalid)
    except sqlite3.DatabaseError:
        pass
    else:
        raise AssertionError('invalid backup must be rejected')
    assert read_value(db) == 'keep'


def test_delete_backup_rejects_arbitrary_paths(tmp_path):
    db = tmp_path / 'data' / 'comicbox.sqlite3'
    make_db(db, 'value')
    item = database_admin.create_backup(db)
    assert database_admin.delete_backup(db, item['name']) is True
    assert database_admin.delete_backup(db, '../comicbox.sqlite3') is False


def test_restore_reports_source_and_record_counts(tmp_path):
    db = tmp_path / 'data' / 'comicbox.sqlite3'
    uploaded = tmp_path / 'user-upload.sqlite3'
    make_db(db, 'old')
    with sqlite3.connect(uploaded) as conn:
        conn.execute('CREATE TABLE library_cache (value TEXT)')
        conn.executemany('INSERT INTO library_cache(value) VALUES (?)', [('a',), ('b',), ('c',)])
    result = database_admin.restore_backup(db, uploaded, source_name='chosen-backup.sqlite3')
    assert result['source_name'] == 'chosen-backup.sqlite3'
    assert result['before_library_cache_count'] == 1
    assert result['source_library_cache_count'] == 3
    assert result['library_cache_count'] == 3
    assert result['integrity_check'] == 'ok'
