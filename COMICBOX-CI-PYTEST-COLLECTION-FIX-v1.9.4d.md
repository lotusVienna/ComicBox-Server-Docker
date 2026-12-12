# ComicBox v1.9.4d — CI Pytest Collection Fix

## Problem
GitHub Actions collected tests from both `server/tests/` and an unintended nested `server/server/tests/` directory. The duplicate basenames caused pytest `import file mismatch` errors before tests could run.

## Fix
Added `server/pytest.ini` with `testpaths = tests` so pytest, when run from the `server` working directory, collects only the canonical `server/tests/` suite and does not recurse into nested duplicate directories.

## Preserved behavior
The v1.9.4c navigation fix remains in `server/web/app.js`: when the admin view is open, the top-left Back button calls `closeAdmin()` and returns to the ComicBox library without invoking browser history navigation.

## Validation
- ZIP integrity checked after packaging.
- The CI workflow continues to run `python -m pytest -v` from `server/`; pytest.ini applies automatically.
- GitHub Actions and iStoreOS runtime validation must still be run after publishing/deploying this package.
