# ComicBox Server v1.9.3 — Desktop sidebar viewport anchoring

## Issue
At the bottom of long admin pages, the sidebar footer could stop above the browser viewport bottom. A sticky sidebar is constrained by its containing grid row, whose height follows the main content, so the footer was not guaranteed to remain visible near the document end.

## Fix
- On desktop (min-width 701px), keep the global top bar sticky at the viewport top.
- Anchor the sidebar independently with `position: fixed; top: 62px; bottom: 0`.
- Keep the service-status footer as a flex item at the bottom of the fixed sidebar; only the navigation area scrolls.
- Offset the main admin content by the sidebar width.
- Preserve mobile navigation overrides.
- Bump stylesheet cache version to admin-mobile-v1.9.3.

## Validation
- Pytest: 56 passed; 2 existing FastAPI deprecation warnings.
- Direct stylesheet assertions: 5/5 passed.
- ZIP integrity verified.
- Browser/iStoreOS live visual verification not performed.
