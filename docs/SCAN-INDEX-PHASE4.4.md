# ComicBox Scan & Index — Phase 4.4

## Scope

Phase 4.4 adds an explicit incremental scan mode and persistent per-file scan errors while preserving the existing full scan and cooperative task controls.

## Scan modes

- **Full scan** (`POST /api/admin/scan/start?scan_type=full`): reparses discovered archives.
- **Incremental scan** (`POST /api/admin/scan/start?scan_type=incremental`): reuses the cached payload only when both file modification time and file size match; new or changed archives are parsed again.

Both modes enumerate the library root so they can identify missing paths. A completed scan removes cache rows for paths no longer present. An archive that is still present but cannot be read is treated as an error; if a last-known-good cache row exists, that row is retained rather than discarded.

## Metrics

Task state reports `added`, `changed`, `unchanged`, `removed`, and `errors`, in addition to the existing processed/success/failed counters. These values are persisted in `library_scan_tasks`, with additive SQLite column migration for existing databases.

## Error records

`library_scan_errors` stores task ID, relative comic path, exception type, message (truncated to 1000 characters), and timestamp. The latest records are available at `GET /api/admin/scan/errors?limit=8` (limit 1–500). The table is capped at the newest 5,000 records to bound database growth.

## Safety

- Scan never modifies or deletes source comic archives.
- A failed parse of an existing archive preserves its last known-good index row.
- Missing paths are removed from the cache only after a completed directory enumeration and scan commit.
- Cancellation still exits before committing the in-progress scan snapshot.
- Reading progress remains loaded from the existing `reading_progress` table.

## UI

The Scan & Index page offers Full Scan and Incremental Scan, displays change counters, and lists recent scan errors. Pause/resume/cancel controls remain available during either mode.

## Acceptance

Automated tests cover added/changed/unchanged/removed paths and preservation of a cached row when an existing archive becomes corrupt. iStoreOS real-world NAS behavior still requires deployment verification.
