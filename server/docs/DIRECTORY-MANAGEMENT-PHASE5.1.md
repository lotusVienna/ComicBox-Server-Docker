# Directory Management Phase 5.1 — Real Directory Tree

## Scope
- Replace the Directory Management demo data with a live directory browser.
- Read directory contents from the configured Docker-mounted library root.
- Show the active library root, current path, direct CBZ/CBX count, and immediate child-directory count.
- Show each child directory's direct CBZ/CBX count and immediate child-directory count.
- Navigate into child directories, move to the parent, return to the original mount root, and refresh.

## Safety
- Paths must resolve inside `_CONFIGURED_LIBRARY_MOUNT_ROOT`.
- Symbolic links resolving outside the mounted root are excluded.
- No file/folder create, move, rename, or delete operation is exposed.
- Counts are non-recursive: each displayed directory's direct contents are counted. This avoids a full NAS traversal on each navigation.
- This phase does not change `library_root`, trigger scans, or modify the database.

## Validation
- `PYTHONPATH=. pytest -q`: 105 passed, 3 warnings.
- `node --check web/app.js`: passed.
- `python -m compileall -q app`: passed.
- The new API test verifies real directories, direct archive counts, nested navigation, and rejection of an outside path/symlink.

## Not yet verified
- iStoreOS browser acceptance against the user's actual NAS mount.
- Behavior with a disconnected or stale NAS mount; mount-state detection is planned for a later phase.
- Recursive capacity and full-tree totals are intentionally not part of Phase 5.1.
