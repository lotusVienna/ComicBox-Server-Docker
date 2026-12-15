# ComicBox Phase 6.0 — Authentication Foundation

## Scope
This phase adds the authentication data foundation only. It does **not** enable login enforcement, add login pages, or change public HTTP/API behavior. Those changes are reserved for later phases and must be deployed only after their own acceptance tests.

## Implemented
- Additive, transactional SQLite migration for `comicbox_schema_migrations`, `users`, `user_sessions`, and `auth_logs`.
- Argon2id password hashing and verification (`argon2-cffi`), with 12–128 character password policy.
- First-administrator creation function that uses an immediate SQLite write transaction and refuses a second administrator initialization.
- Case-insensitive unique usernames with a conservative ASCII username policy (3–32 chars: letters, digits, dot, underscore, hyphen).
- CLI commands: `status`, `migrate`, `create-admin --username ...`, `reset-password --username ...`.
- CLI password entry uses `getpass`; passwords are not accepted as command-line arguments.
- Password reset revokes every active session for the target account and writes an audit event.
- Session schema stores token hashes only; a foundation helper creates random session and CSRF tokens without persisting raw values.
- Application startup applies the additive auth migration after runtime configuration is loaded.

## Production commands

```bash
# Check current state (read-only; does not create a missing database)
docker exec -it comicbox-web python -m app.auth_cli status

# Apply migration explicitly (normally also applied on application startup)
docker exec -it comicbox-web python -m app.auth_cli migrate

# Create the first administrator; password is prompted without echo
docker exec -it comicbox-web python -m app.auth_cli create-admin --username admin

# Recover/reset an account password; all its sessions are revoked
docker exec -it comicbox-web python -m app.auth_cli reset-password --username admin
```

The CLI uses `COMICBOX_DATABASE_PATH`, defaulting to `/data/comicbox-server.sqlite3`. An optional `--database` argument can target an explicit path for controlled maintenance and tests.

## Database and rollback
- Existing ComicBox tables and records are not rewritten or deleted.
- Migration is additive and idempotent.
- A pre-authentication backup can be restored; the next application startup reapplies the auth schema migration. This phase does not yet include login/session enforcement, so an old backup does not lock the application out.
- Continue backing up `/data/security/gtb-token.key` together with the SQLite database as required by the existing GTB token encryption design.

## Security boundaries
- No default username or password is created.
- No HTTP endpoint can create the first administrator in this phase.
- Only an operator with container/host CLI access can initialize or reset accounts.
- No login middleware or API protection is enabled in this phase.
- GTB authentication and `X-GTB-Service-Token` behavior are unchanged.
- Do not expose this phase as a completed authentication system; Phase 6.1+ is required before claiming that ComicBox is protected by account login.

## Validation
See the release validation record in the Phase 6.0 delivery notes. Real iStoreOS Docker validation remains a separate acceptance step.
