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

## Phase 2.1 accuracy notes
- Container uptime is estimated from PID 1 start ticks and `/proc/uptime`; application uptime is separately measured from the Python process start. If proc data is unavailable, the UI shows unavailable rather than `0`.
- Memory working set deducts `inactive_file` (cgroup v2) or `total_inactive_file` (v1) when exposed. The deducted cache is shown separately; exact Docker CLI parity can vary by cgroup/kernel version.
- Network rates are derived from two in-memory cumulative-counter samples. First sample has no rate. Counters are namespace-wide, not per-process.
- Storage includes the backing mount point and filesystem/source when available. Capacity is filesystem capacity, not directory content size.


## Phase 2.2 – GTB health semantics
- GTB does not expose an API-version mechanism; ComicBox no longer requests or displays an API version.
- Health uses only the existing `GET /api/v1/health` endpoint with the server-side Service Token.
- Status distinguishes connected/authenticated (200), token rejected (401), forbidden (403), service error (5xx), other HTTP errors, timeout, and connection failure.
- No token, response body, or credential is exposed to the browser.
