# Database Management

The admin database page reports live SQLite file metadata (database, WAL, SHM) without running a full integrity scan on page refresh.

## Backups

Manual backups use SQLite's online Backup API and are stored in `database-backups/` beside the configured database file. This captures a transactionally consistent database including committed WAL content. Backups can be listed, downloaded, and deleted from the admin page.

## Restore

A restore upload accepts `.sqlite3`, `.sqlite`, or `.db` files up to 2 GiB. Before restore, the server validates SQLite `quick_check` and requires the ComicBox `library_cache` table. It then creates a safety backup of the current database and uses SQLite's Backup API to restore into the live database. Restore should only be performed when no scan or write task is running. After restore, reload the admin page.

No automatic backup schedule or retention deletion is enabled. Backup storage consumes disk space and must be managed by the operator.
