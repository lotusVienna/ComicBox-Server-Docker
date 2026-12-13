# ComicBox System Status – Lightweight Container Monitoring

## Scope
- Container only. No host agent, Docker socket, extra monitoring container, or host-wide metrics.
- CPU usage is derived from cgroup CPU counters; the first sample may be unavailable.
- Memory usage/limit is read from cgroup counters when supported.
- Process count is read from numeric `/proc` entries.
- Network RX/TX are cumulative bytes from non-loopback interfaces visible inside the container. These are container namespace counters, not per-application traffic.
- Library and data storage report the filesystem containing each configured path, not the size of the directory contents. Results are cached for 60 seconds.
- SQLite routine refresh reads file metadata and WAL/SHM sizes only. It does not run an integrity scan. Full `PRAGMA quick_check` is manual via `POST /api/admin/system-status/database-check`.
- GTB health is checked server-side and cached for 60 seconds. The Service Token is never returned.

## Refresh and resource policy
- System Status page refresh: every 5 seconds, only while the page is active and the browser tab is visible.
- CPU, memory, and network: sampled/read on the 5-second page cadence.
- Storage: cached for 60 seconds.
- GTB: checked at most once per 60 seconds.
- SQLite metadata: cached for 10 seconds; full integrity check is manual only.
- Monitoring history is not persisted; there is no monitoring database growth.

## API
- `GET /api/admin/system-status` – current container status and lightweight metrics.
- `POST /api/admin/system-status/database-check` – manually run a read-only SQLite `quick_check`.

## Limitations
- No Docker Engine metadata such as image digest or restart count because the container has no Docker API/socket access.
- No host-wide CPU or memory metrics.
- Network counters are cumulative interface counters and reset when the network namespace/container is recreated.
- Storage capacity is filesystem capacity for the path. It must not be interpreted as the directory's own file size.
