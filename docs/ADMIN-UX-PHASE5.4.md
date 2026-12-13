# Phase 5.4 — Administration UX Improvements

## 1. Global Back button
- `openAdmin()` now recalculates the global Back button state after switching to the admin view.
- Entering the admin area from the library root enables Back; Back returns to the library root.
- Entering from a series/folder retains the existing folder state; Back returns to that series/folder.
- No browser-history navigation is introduced.

## 2. Online Gallery queue pagination
- Queue is paginated at 10 jobs per page.
- Previous/Next controls and page/total indicators appear only when more than 10 jobs exist.
- Current page is clamped when queue size changes during polling/removal.

## 3. Directory structure
- Renamed the panel heading from “真实目录结构” to “目录结构”.
- Folder icon, name and disclosure arrow now use fixed grid columns for consistent alignment.

## 4. Administration typography
- Core interactive and operational text is at least 16px: navigation, buttons, inputs, table content, folder rows, job titles, job status, queue metadata and actions.
- Secondary explanatory text is at least 14px.
- Small decorative breadcrumbs and section labels remain 13px to preserve hierarchy.

## Validation
- `pytest -q`: 109 passed, 3 warnings.
- Warnings are existing FastAPI lifecycle deprecations and intentional duplicate ZIP-member fixture warning.
- JavaScript syntax and Python compile checks are included in release validation.
- iStoreOS real-browser acceptance remains pending.
