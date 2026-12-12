# ComicBox Server v1.8 — Library pagination UI

## Changes
- Moved the page-size selector and previous/current/next controls from the table footer to the far right of the bulk-selection toolbar (the row shown in screenshot 3).
- Styled the page-size selector for the dark UI: custom chevron, rounded border, hover and focus states.
- Refined pagination buttons to match the existing dark theme.
- Kept the result-range count in the table footer.
- No changes to pagination behavior, filtering, sorting, or bulk-edit logic.

## Validation
- Pytest: 58 passed.
- Node JavaScript syntax check: passed.
- ZIP integrity: verified.
- Docker build and live iStoreOS integration were not run.
