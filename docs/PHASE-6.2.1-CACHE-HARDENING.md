# ComicBox Phase 6.2.1 — API Cache Hardening

Date: 2026-12-16

## Scope

- Audited the FastAPI route surface and authentication middleware in `server/app/main.py`.
- Confirmed `/api/` requests pass through the authentication middleware, with only `/api/health`, `/api/auth/login`, and `/api/auth/me` exempted from the login requirement.
- Confirmed `/api/admin/` routes additionally require the `administrator` role.
- Confirmed unsafe HTTP methods require the session-bound `X-CSRF-Token` header.

## Changes

- All `/api/` responses now carry `Cache-Control: private, no-store` and `Pragma: no-cache`.
- This includes protected API responses, login/session bootstrap responses, comic page images, folder cover images, and database backup downloads.
- Authentication/authorization/CSRF rejection responses remain non-cacheable.
- Added regression assertions for no-store headers on library, comic page, folder cover, and health responses.

## Verification

- Full server test suite: **129 passed, 3 warnings**.
- Warnings: FastAPI `on_event` deprecation (2) and an intentional duplicate ZIP member warning in a ZIP security test (1).
- This is automated source/test verification. It does not replace rebuilding and deploying the image on iStoreOS and repeating browser acceptance tests.

## Deployment note

Build and deploy this source package as a new ComicBox server image. After deployment, verify response headers for `/api/library`, `/api/comics/.../pages/...`, and `/api/folders/.../cover` show `Cache-Control: private, no-store`. Do not modify the live database or trigger a library scan as part of this cache-header verification.
