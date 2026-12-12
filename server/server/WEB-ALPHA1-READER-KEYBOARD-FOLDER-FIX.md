# ComicBox Server Alpha 1.4 — Folder Tree, Covers & Reader Controls

## Changes

- Replaced the flat sidebar category list with a collapsible hierarchical directory tree.
- Selecting a directory in the sidebar opens that directory in the main shelf; expanding/collapsing the tree does not change the selected shelf.
- Folder cards now use the first available comic cover from that folder or its descendants instead of a generic folder emoji.
- Reader keyboard controls are now:
  - Up / Down: smooth vertical scrolling by approximately 72% of the viewport, allowing the reader to inspect the full current image before continuing down to the next page.
  - Left / Right: previous / next comic in the same directory.
- Mobile touch scrolling remains native vertical scrolling.
- Preserved local snapshot cache, SQLite library cache, background NAS refresh, read-progress persistence, and NAS read-only mount assumptions.

## Validation

- `node --check server/web/app.js`: passed.
- `python -m compileall -q server/app`: passed.
- `PYTHONPATH=. python -m pytest -q tests` from `server/`: 13 passed.
- Two existing FastAPI `on_event` deprecation warnings remain; no test failures.
