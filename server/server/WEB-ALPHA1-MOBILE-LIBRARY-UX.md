# ComicBox Web Alpha 1 — Mobile Library UX Update

## Changes
- On phone/tablet widths, the folder tree opens as a left-side drawer from the hamburger button placed immediately after Refresh.
- The brand/status/refresh/menu header stays pinned to the top while browsing the library.
- The mobile `Recently added` and `Recently read` tabs are hidden and their views are available in the unified `Sort` menu.
- The format filter is removed from the library toolbar.
- The mobile sort menu groups title/page sorting separately from recently-added/recently-read sorting, with an inset divider.
- Desktop retains the existing folder sidebar, tabs, and native sort selector.

## Files changed
- `server/web/index.html`
- `server/web/app.js`
- `server/web/style.css`
- `server/tests/test_api.py`

## Validation
- `node --check server/web/app.js`
- `PYTHONPATH=. pytest -q`: 16 passed (2 existing FastAPI lifecycle deprecation warnings)
