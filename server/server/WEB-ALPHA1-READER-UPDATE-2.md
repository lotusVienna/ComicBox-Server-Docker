# ComicBox Server Alpha 1 — Web Reader & Library Update 2

## Changes

- Added a subtle, inset separator after each page in continuous reading mode so adjacent pages are easier to distinguish.
- Added a visible **Start Reading** action to every comic card. It opens the reader directly after the comic detail API responds, providing a clear desktop entry point while preserving the existing detail-page click behavior.
- Added a desktop library sidebar with folder/category navigation; the mobile layout keeps the compact category selector.
- Improved desktop shelf layout and card spacing.
- Decoupled server connection status from the full library scan: `/api/health` is checked independently, so the connection indicator can become ready before NAS library enumeration finishes.
- Versioned static asset URLs to avoid stale browser-cached JavaScript/CSS after deployment.
- Preserved the Docker Hub publishing workflow: pushes to `feature/server-alpha1` publish `alpha1`, branch and SHA tags; PR builds do not publish.

## Validation

- `python -m pytest -q`: 13 passed.
- `node --check server/web/app.js`: passed.
- Windows desktop application source was not modified.
- NAS source archives are not modified; reading progress remains in the server SQLite database.
