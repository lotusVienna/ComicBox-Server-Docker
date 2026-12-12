# ComicBox Server v1.9.1 — Desktop admin sidebar sticky fix

## Root cause
The v1.9 stylesheet contained a later desktop override that changed the admin sidebar from the grid's sticky positioning to `position: fixed`, then compensated with a left margin on the main content. This conflicted with the original admin grid and could make the sidebar appear detached from the page top while scrolling.

## Fix
- Keep the desktop sidebar inside the existing two-column admin grid.
- Use `position: sticky; top: 0; align-self: start`.
- Remove the fixed-position offset and compensating main-content margin.
- Preserve the mobile horizontal navigation overrides.
- Preserve the sidebar's bottom service indicator behavior.

## Validation
- Pytest: 63 passed; 2 existing FastAPI deprecation warnings.
- Live browser/iStoreOS visual verification was not run.
