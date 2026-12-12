# ComicBox Server — Remove Admin Authentication

## Scope
- Removed automatic ComicBox administrator creation and temporary-password output.
- Removed the administrator-session middleware and login/status/logout/change-password endpoints.
- Removed administrator password/session helpers and stopped creating administrator tables on startup.
- Kept GTB credential encryption (AES-256-GCM), persistent key handling, and GTB connection storage.
- GTB management endpoints no longer require a ComicBox administrator cookie.

## Important security boundary
This build does not provide an application-level login gate for `/api/admin/*`. Restrict access to the CB Server administration port through the trusted LAN/firewall/reverse-proxy boundary. Do not expose port 8780 directly to the public Internet.

Existing `cb_admin` and `cb_admin_sessions` tables in an already-used SQLite database are left untouched; the application no longer reads or writes them. No database or GTB credential data is deleted.

## Validation
- Python compileall: passed.
- Pytest: see release validation result; tests include unauthenticated GTB connection status and absence of the old login API.
