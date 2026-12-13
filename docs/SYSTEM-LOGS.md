# System Logs

ComicBox stores application event logs in the existing SQLite database configured by
`COMICBOX_DATABASE_PATH`. The log table is created automatically and shares the
persistent `comicbox_data` volume in the Docker Compose deployment.

## Recorded events

- Service startup.
- Library scan start, completion and failure.
- GTB pairing and disconnect operations.
- Gallery download job submission and task actions.
- Library root changes and CBX metadata edits.
- HTTP 5xx responses and unhandled request exceptions.

Sensitive credentials, request bodies and authorization headers are not written to
the log table. HTTP request paths are recorded without query strings.

## API

- `GET /api/admin/logs`: paginated records. Supports `level`, `category`, `q`,
  `start`, `end`, `page` and `page_size` (10–100).
- `GET /api/admin/logs/export`: exports the current filter as UTF-8 CSV.
- `POST /api/admin/logs/cleanup`: deletes records older than `older_than_days`
  (1–3650); the UI uses 90 days.

The response includes filtered pagination metadata, all-time severity counts and
available categories. The UI refreshes the current log view every 15 seconds while
the Logs panel is open.

## Retention and storage

Automatic retention is 90 days with a maximum target of 20,000 rows. Cleanup can
also be triggered manually from the Logs page. Logs are operational diagnostics,
not an immutable security audit trail.
