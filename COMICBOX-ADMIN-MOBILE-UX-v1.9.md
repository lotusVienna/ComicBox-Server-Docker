# ComicBox Server v1.9 — Mobile Admin UI

## Changes
- Reworked the admin sidebar on phone screens into a compact horizontal, scrollable navigation strip.
- Removed the fixed 64px sidebar rail and main-content offset on mobile, restoring full-width content.
- Kept the brand visible while hiding secondary sidebar labels to reduce vertical use.
- Tightened the global top bar and prevented the server status label from wrapping into two lines.
- Refined mobile dashboard cards, spacing, typography, and recent-scan summary.
- Kept two-column KPI cards on normal phones and switches to one column on narrow screens (390px and below).
- Added horizontal scrolling for wide admin tables instead of clipping the page.
- Made settings grids and modal dialogs fit the phone viewport.
- Updated stylesheet cache version to admin-mobile-v1.9.

## Validation
- Pytest: 61 passed; 2 existing FastAPI on_event deprecation warnings.
- CSS/HTML responsive regression assertions passed.
- Browser screenshot and live iStoreOS validation were not run.
