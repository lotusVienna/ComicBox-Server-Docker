# ComicBox Web Alpha 1.3 — Instant Library Cache & Main Program Mode A

- Browser localStorage snapshot is rendered before network refresh.
- Server SQLite library_cache stores serialized comic metadata and reading progress.
- API `/api/library` returns the cached snapshot immediately and reports `scanning`.
- Background worker refreshes the snapshot; manual refresh uses `POST /api/library/refresh`.
- The first scan is asynchronous; on an empty cache the UI shows an indexing message and polls until ready.
- PC Main Program Mode A navigation is reproduced: current folder shows archives directly inside it and immediate child folders that contain comics. Child folders are separate folder cards, not mixed into volume sorting.
- Volume titles use natural numeric ordering (e.g. 2 before 10). Folder cards are sorted separately.
- CBX metadata remains available for search/category labels; original NAS archives are read-only and never modified.
- Browser caches the JSON snapshot in localStorage. Page image responses retain HTTP cache headers.
