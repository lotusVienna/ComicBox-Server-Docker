# Phase 6.1.1 — Login initialization fixes

## User-reported issues
1. After a successful login, the library remained at “正在读取缓存…”. Clicking the ComicBox logo or refreshing then loaded the library.
2. On browser refresh, the login form briefly appeared before the existing Session was restored.

## Root causes
- The login-submit success path hid the login gate but did not start the library initialization routine. The library was only initialized in the page-load Session restoration path.
- The login gate was shown immediately on every page load, before `/api/auth/me` completed.

## Changes
- Successful login now switches to the library view and calls `loadLibrary()` immediately.
- The login gate starts hidden while the Session is checked.
- A neutral “正在验证登录状态…” screen covers the application during the check; the login form is shown only when the server confirms there is no valid Session.
- Existing Session restoration uses `cache: no-store` for `/api/auth/me`.
- Updated CSS/JS cache-busting identifiers to `phase6.1.1`.

## Scope and safety
- No database schema changes.
- No user/session records are deleted or recreated.
- No comic index, CBX files, library cache, or GTB credentials are modified.
- This is a frontend initialization fix only. It does not implement Phase 6.2 API-wide authorization.
