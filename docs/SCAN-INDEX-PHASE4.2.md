# ComicBox Scan & Index — Phase 4.2

## Scope

This phase connects the existing library archive scanner to a real scan-task status API and the Admin > Scan & Index page. It does not introduce pause/resume/cancel controls or a separate task-history UI.

## Implemented

- Reuses the existing `_archives`, `inspect_archive`, `classify_comic`, and SQLite `library_cache` pipeline.
- Adds persistent `library_scan_tasks` state in the existing SQLite database.
- Adds `GET /api/admin/scan/status` for current task state and actual indexed-record count.
- Adds `POST /api/admin/scan/start` for an explicit full scan; duplicate starts are rejected while a scan is active.
- Tracks total files, processed files, successful files, failed files, current relative file, elapsed time, and progress percentage.
- Persists task state at startup, after progress batches, and at completion/failure.
- On service restart, a previously running task is marked `interrupted`; the existing cache is retained and a later scan can be started manually.
- The Admin page polls status every 2.5 seconds only while visible and active. Leaving the page or hiding the browser stops polling, not the server-side scan.
- Per-file archive errors are counted and written to system logs. Existing library cache is only replaced after the scan reaches its commit stage.

## Safety boundaries

- No original CBZ/CBX files are modified or deleted.
- No separate database or monitoring container is added.
- Existing `library_cache` and `reading_progress` tables are retained.
- No pause/resume/cancel operation is exposed in this phase.

## Validation

- Pytest: 90 passed.
- JavaScript syntax check: pending package validation.
- iStoreOS real-host scan acceptance: pending.
