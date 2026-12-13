# ComicBox System Status – Phase 1

The administration System Status page now reads live data from `GET /api/admin/system-status`.

## Data scope
- Service uptime is the current ComicBox process uptime.
- CPU and memory are container-scoped and read from available cgroup counters/limits. CPU may be unavailable on unsupported cgroup layouts and may be empty on the first sample.
- Library and data storage values come from `shutil.disk_usage()` on the actual configured mount paths. These are filesystem capacity figures, not the size of the ComicBox library directory.
- SQLite status uses a read-only `PRAGMA quick_check`; database size is the actual file size.
- GTB is checked server-side using the encrypted saved credential. The Service Token is never returned by this endpoint.
- Host-wide CPU/memory metrics are intentionally marked unavailable; no host metrics are fabricated from container values.

## API
`GET /api/admin/system-status`

Returns service, resources, storage, database, GTB, platform, and generation timestamp fields. Refresh is initiated when the System Status page is opened or when the user clicks “立即刷新”.

## Limitations
Docker Engine details such as image digest and restart count are not queried because the current container has no Docker socket/API access. Host-wide metrics require a separately designed, least-privilege host metrics integration.
