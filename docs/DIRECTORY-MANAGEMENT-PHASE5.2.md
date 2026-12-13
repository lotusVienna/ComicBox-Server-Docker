# Directory Management Phase 5.2 — Recursive Statistics and Storage Availability

## Scope

- Extends `GET /api/admin/directories` with bounded recursive CBZ/CBX counts and archive byte totals.
- Reports direct child directory counts and per-child recursive comic counts / archive bytes.
- Reports container-side directory availability and mount metadata from `/proc/self/mountinfo`.
- Does not modify comic files, database indexes, scan state, or the active library root.
- Does not start a scan.

## Safety and performance

- Traversal never follows symbolic links.
- Every resolved directory must remain inside the original configured Docker mount root.
- Recursive statistics stop after 10,000 directory entries per traversal and report `stats_truncated=true` when the cap is reached.
- Unreadable entries are skipped and counted in `stats_errors`; a partial result is not presented as complete.
- `archive_bytes` is the sum of on-disk file sizes for `.cbz` and `.cbx` files only. It is not NAS free space or total directory allocation.
- `storage.status=available` means the path is accessible from inside the container. It does not prove that a remote NAS server is healthy; mountpoint/filesystem/source are informational metadata from the container mount table.

## API additions

`GET /api/admin/directories` now returns:

- `recursive_comic_count`
- `archive_bytes`
- `recursive_directory_count`
- `stats_truncated`, `stats_errors`, `entries_visited`
- `direct_archive_bytes`
- `storage.status`, `storage.mountpoint`, `storage.filesystem`, `storage.source`, `storage.device_id`, `storage.note`

Each child directory includes its own bounded recursive counts and archive byte total.

## Validation

- pytest: 105 passed, 3 warnings.
- `python -m compileall -q app`: passed.
- `node --check web/app.js`: passed.
- ZIP integrity: verified after packaging.

Warnings are existing FastAPI `on_event` deprecations and the intentional duplicate-ZIP-member fixture warning.

## Not yet verified

- Real iStoreOS / NAS performance and mount-disconnect behavior.
- Recursive totals on the user's full production library.
- Remote NAS health beyond container-side path and mount metadata.
