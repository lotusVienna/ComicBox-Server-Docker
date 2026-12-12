# ComicBox Server v1.8 — Dual library pagination controls

## Changes
- Styled the page-size dropdown with a custom chevron, dark theme, hover/focus states.
- Refined previous/next buttons and page indicator spacing, borders, hover and active feedback.
- Kept the bottom pagination controls.
- Added a second pagination control group at the far right of the library table bulk-selection toolbar.
- Both groups share one page/page-size state: changing page size or navigating in either group updates both.
- Page-size choices remain 30, 50, and 100 comics.
- Search, format filter, and sort still reset pagination to page 1.

## Validation
- Pytest: 58 passed, 2 existing FastAPI deprecation warnings.
- Node JavaScript syntax check: passed.
- ZIP integrity: verified.
- Docker build and live iStoreOS integration were not run.
