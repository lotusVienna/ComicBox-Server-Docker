# ComicBox Phase 5.3 — Directory Search, Sorting, Storage Clarity & Index Status

## Changes
- Added client-side search over the current directory's child directories.
- Added sorting by name, recursive comic count, archive bytes, and indexed comic count.
- Directory rows now show recursive CBZ/CBX count, archive size, descendant directory count, and index coverage.
- Directory API compares filesystem paths with `library_cache.comic_path` relative to the active library root and reports indexed, unindexed, and partial status.
- Storage UI distinguishes container path accessibility from remote NAS health. Remote NAS health is explicitly `unknown`; no claim of NAS server health is made.
- Existing mount boundary, symlink exclusion, bounded traversal, and manual scan behavior are preserved.

## API additions
`GET /api/admin/directories` now includes:
- `indexed_comic_count`
- `unindexed_comic_count`
- `index_status`: `indexed`, `partial`, or `not_indexed`
- `storage.container_access`
- `storage.remote_nas_health` (`unknown`)

Each directory entry includes the same index coverage fields.

## Validation
- `pytest -q`: 106 passed, 3 warnings.
- Warnings: existing FastAPI `on_event` deprecations and intentional duplicate ZIP-member fixture warning.
- Python compile and JavaScript syntax checks: see release validation record.
- iStoreOS/NAS real-host validation remains pending.

## Safety
No files are moved, renamed, or deleted. Search and sorting are client-side over the already returned current-directory list. No scan is started by opening Directory Management.
