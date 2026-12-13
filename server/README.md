# CBWeb Backend

FastAPI backend for ComicBox Web. The browser-facing management and reader UI is served by this service.

## Responsibilities

- Read-only browsing and reading of CBZ/CBX archives.
- Library index and reading progress database.
- Controlled CBX metadata operations under separately configured write permissions.
- Gallery import API bridge to the independent GTB service.
- Validation and promotion of GTB-produced CBX packages from shared staging into `ComicBox-Imports`.

## Gallery service connection

The backend calls GTB using:

- `COMICBOX_GTB_URL` (Docker service URL, normally `http://gtb:8781`)
- `COMICBOX_GTB_SERVICE_TOKEN` (server-only secret sent as `X-GTB-Service-Token`)
- `COMICBOX_GALLERY_STAGING_ROOT` (read-only shared staging mount)
- `COMICBOX_GALLERY_IMPORT_ROOT` (dedicated writable import folder inside `/library`)

The token is never returned by any API or embedded in `web/` assets.

## Local development

```bash
cd server
python -m pip install -r requirements.txt -r requirements-dev.txt
COMICBOX_LIBRARY_ROOT=/path/to/Comics uvicorn app.main:app --host 127.0.0.1 --port 8780
```

Gallery endpoints require a reachable GTB service and a matching service token.

## Storage

- SQLite identity/cache/reading-progress data: `/data/comicbox-server.sqlite3`.
- Library mount: `/library` (read-only).
- Formal import destination: `/library/ComicBox-Imports` (dedicated writable child mount).
- GTB staging: `/staging` (read-only from CBWeb).

Do not delete the `comicbox_data` Docker volume; it contains server-side identity mappings and reading progress.

### CBX ZIP expansion limits

The scanner defaults to a maximum declared uncompressed size of 1 GiB per ZIP member and 8 GiB per archive, to support large animated GIF/WebP CBX files while retaining ZIP-bomb safeguards. These byte limits can be overridden with positive integer environment variables:

- `COMICBOX_MAX_ZIP_MEMBER_BYTES`
- `COMICBOX_MAX_ZIP_TOTAL_BYTES`

The 20,000-entry cap, duplicate-member checks, CBX path validation, and CRC checks remain enabled.
