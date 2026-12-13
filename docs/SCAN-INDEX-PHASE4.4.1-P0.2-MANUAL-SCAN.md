# Phase 4.4.1 P0.2 — Manual Scan Only

## Change

ComicBox no longer starts a full library scan automatically during FastAPI service startup.

Previously, `_startup_library_cache()` called `_start_library_refresh()` after preparing the database tables. This meant a container restart or service restart could trigger a full scan, even if the user only opened the Scan & Index page to inspect status.

The startup hook now only:
- loads runtime configuration;
- ensures library and scan tables exist;
- marks stale running tasks as interrupted;
- clears the persisted scanning flag;
- initializes system logging.

Scanning is user-initiated through the existing **Start Full Scan** or **Start Incremental Scan** controls. The Scan & Index page continues to load status and poll an already-running task; it does not start a new task.

Changing the configured library root continues to start a scan, because that action changes the scan target and requires the index to be refreshed.

## Safety and compatibility

- Existing cached index data is retained at startup.
- No database schema changes.
- No frontend layout changes.
- Existing pause, resume, cancel, and status refresh endpoints are unchanged.
- Manual scan API remains `/api/admin/scan/start`.

## Validation

- Added regression test: `test_service_startup_does_not_trigger_automatic_scan`.
- Full automated suite: **104 passed, 3 warnings**.
- Python compilation check: passed.
- ZIP package integrity: checked separately.
- iStoreOS real-host acceptance: pending.

The 3 warnings are the existing FastAPI `on_event` deprecation warnings and the intentional duplicate ZIP-member warning from a security test.
