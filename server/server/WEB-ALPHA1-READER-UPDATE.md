# Web Library & Reader Update

- Library tabs: all comics, recently added (filesystem mtime), recently read.
- Categories: CBX `series`/`title` metadata first, then top-level NAS folder, then filename fallback.
- Category data is derived at scan time; original CBX/CBZ archives are never modified.
- Reading progress is stored in the server SQLite database at `reading_progress`.
- Reader uses vertical single-page flow on mobile and desktop, lazy image loading, next-page preloading, resume position, fullscreen, and fit-width toggle.
- Desktop ArrowLeft/ArrowRight move between pages; ArrowUp/ArrowDown switch comics in the same folder.
- Existing API page endpoint and read-only NAS mount are retained.
