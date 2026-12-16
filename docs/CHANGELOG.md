# Changelog

## v1.9.4g — Library navigation back-button fix
- Update the global back-button state after every library render, including folder-card navigation.
- Enable Back immediately when entering a series or nested folder; disable it only at the library root.
- Preserve detail → library and reader → detail navigation; never call browser history back.

文档整理与功能变更摘要

本文合并原 ZIP 中的开发记录。它是功能摘要，不代表每个版本均已完成 Docker 或 iStoreOS 实机验收。

## 漫画库分页

### v1.7
- 移除漫画列表每行的“查看”操作，保留“编辑信息”。
- 将“加载更多”改为分页。
- 每页支持 30、50、100 本。
- 搜索、格式筛选和排序变化后回到第一页。
- 当前页全选仅作用于当前页。

### v1.8
- 美化分页下拉框、上一页/下一页按钮和页码显示。
- 顶部批量选择工具栏右侧与表格底部同时显示分页控件。
- 两组控件共用页码与每页数量状态。

## GTB Service Token 集成

### v1
- 使用 `GET /api/v1/health` 和 `X-GTB-Service-Token` 配对。
- 使用 v1 路由访问 state、jobs、job actions 和 settings。
- 移除环境变量 Token 回退，要求显式配对。
- 保留 AES-256-GCM 加密存储。

### v1.2 / v1.2.1
- 完善配对后状态刷新与断开后的状态同步。
- 连接状态不回显 Token。
- 统一连接操作按钮尺寸并增加交互反馈。

### v1.3
- GTB 设置成为唯一设置来源。
- ComicBox 只读展示 GTB 输出目录、图片间隔、限流自动继续和临时文件策略。
- ComicBox 不再编辑 GTB 输出目录或向 GTB 发送过期本地设置。

### v1.5–v1.6.2
- 优化在线画廊导入提示、任务状态文案、连接弹窗和按钮。
- 修正因已移除 DOM 元素导致连接状态更新异常的问题。
- 调整连接面板间距与界面布局。

## 后台界面

### v1.9
- 手机端侧栏改为横向滚动导航。
- 调整手机端统计卡片、表格横向滚动、设置布局和弹窗尺寸。

### v1.9.1–v1.9.4
- 多轮调整桌面端侧栏定位、底部服务状态和滚动容器。
- v1.9.4 记录的目标结构为：桌面端固定视口外壳，主内容独立滚动，侧栏导航独立滚动，服务状态固定在侧栏底部。
- v1.9.4 的自动化测试记录为 59 项通过，但没有完成真实浏览器 / iStoreOS 实机验证。

## 认证变更

- `GTB-2.0-IMPLEMENTATION-STATUS.md` 是较早阶段的管理员认证实施计划/状态记录。
- 后续 `ADMIN-AUTH-REMOVAL.md` 明确记录已移除 CBWeb 管理员认证。
- 因此，旧的“管理员认证已实现”描述不应作为当前行为依据。


## v1.9.4e — 2026-12-12

- 首页（漫画库根页面）的顶部返回按钮自动禁用，并设置 `aria-disabled`。
- 后台返回仍回到漫画库首页；阅读器、详情页和目录层级继续按应用内导航返回。
- 移除首页返回操作中的浏览器历史回退，避免离开 ComicBox。
- Pytest 仅从 `server/tests` 收集测试；清理 ZIP 中重复嵌套的 `server/server` 源码副本及重复文档副本。


## System Logs

- Added SQLite-backed persistent application event logging.
- Added log filtering, severity counters, pagination, 15-second refresh and CSV export.
- Added 90-day cleanup and bounded log retention.
- Added service, library scan, GTB and server-error event records.

## System Status Monitoring – Phase 1
- Replaced the static System Status cards with a live `/api/admin/system-status` endpoint.
- Added container-scoped CPU/memory reporting, actual filesystem capacity for the library and data mounts, SQLite quick-check, process uptime, runtime/version details, and GTB health check.
- Explicitly labels metrics as container-scoped; host-wide metrics are reported unavailable rather than inferred.
- Added automated coverage for healthy and missing storage/database states.


## System Status – Lightweight Monitoring Update
- Added container network RX/TX counters and process count.
- Added 5-second automatic refresh while System Status is active and browser tab is visible.
- Storage filesystem metrics are cached for 60 seconds; GTB health checks are cached for 60 seconds.
- Routine SQLite status now reads file metadata and WAL/SHM sizes only; full integrity check is manual.
- Monitoring history is not persisted; no monitoring-specific disk growth.
- No Docker socket, host agent, or additional monitoring container.

## System Status Phase 2.1 – Data accuracy
- Split container PID 1 uptime estimate from ComicBox application process uptime; unavailable values remain unavailable instead of displaying zero.
- Container process count remains explicitly scoped to `/proc` inside the container and includes the main PID.
- Memory reports a Docker-like working set by deducting reclaimable inactive file cache where cgroup statistics expose it; cache bytes are displayed separately.
- Network now reports cumulative RX/TX counters plus rates calculated from two in-memory samples. The first rate sample is explicitly unavailable.
- Storage cards now identify the backing mount point, filesystem type, and source when `/proc/self/mountinfo` exposes them.
- Small database files render in bytes/KB/MB rather than misleading `0.00 GB` values.
- Monitoring remains memory-only; no metrics history is written to disk.


## Database Management Phase 3

- Replaced the database-management demo panel with live SQLite metadata and backup management.
- Added consistent backups through SQLite's online Backup API; backup files are stored under `database-backups/` beside the configured database.
- Added backup listing, download, and deletion.
- Added SQLite backup upload/restore with a pre-restore safety backup and validation of SQLite integrity and ComicBox schema before touching the live database.
- Added database operation events to system logs.
- Added `python-multipart` for streamed multipart restore uploads; uploads are capped at 2 GiB.
- Routine database status reads remain metadata-only; no automatic full integrity scan and no scheduled backups are introduced.


## Database Management Phase 3.2
- Show a verifiable restore receipt: uploaded filename, integrity/schema checks, restored file size, table and library record counts, and timestamp.
- Re-open and verify the live database after restore; automatically roll back from the pre-restore safety backup if post-write verification fails.
- Include restore source and result details in system logs.

## Phase 4.2 — Real scan task status

- Connected the Scan & Index admin page to the existing archive scanner.
- Added persistent scan task status and real counters in the existing SQLite database.
- Added explicit full-scan start and status APIs, duplicate-start protection, progress polling, per-file failure counts, and interrupted-task marking after service restart.
- Pause/resume/cancel and scan-history UI remain out of scope for this phase.

## Phase 4.3.1 — Scan feedback spacing fix
- Added explicit top spacing between scan task controls and the scan status/feedback message.
- Kept the existing scan task layout, control behavior, and message states unchanged.

## Phase 4.4 — Incremental indexing and scan error management

- Added explicit full and incremental scan modes.
- Incremental scans reuse cached metadata only when file mtime and size are unchanged.
- Added added/changed/unchanged/removed/error counters with SQLite migration and persistence.
- Added persistent per-file scan error records and an API for recent errors.
- Preserve the last known-good index row when an existing archive becomes unreadable.
- Reconcile missing paths only after a completed scan snapshot; source archives remain untouched.
- Added Scan & Index UI controls and change/error summary.

## Directory Management Phase 5.2 — Recursive Statistics and Storage Availability

- Added bounded recursive CBZ/CBX counts and archive file-size totals to directory browsing.
- Added per-child recursive statistics, directory counts, and archive size display.
- Added container-side storage availability and mount metadata reporting.
- Recursive traversal does not follow symlinks, remains inside the configured mount boundary, and stops at 10,000 entries per traversal.
- No scan is started and no comic files, index records, or active library-root settings are modified by browsing.


## 2026-12-13 — Phase 5.3 Directory Management
- Added directory search and sort controls.
- Added per-directory index coverage derived from `library_cache`.
- Clarified container accessibility versus unverified remote NAS health.


## 2026-12-13 — Phase 5.4 Administration UX
- Fixed global Back button state when opening Admin from the library root.
- Added 10-job pagination to Online Gallery import queue.
- Renamed Directory panel and aligned folder icon/name columns.
- Increased administration typography and established 16px core-text / 14px secondary-text minimums.


## 2026-12-15 — Phase 6.0 Authentication Foundation
- Added additive SQLite auth schema migrations for users, sessions, and audit events.
- Added Argon2id password hashing and first-administrator CLI initialization.
- Added CLI auth status, migration, and password recovery commands.
- HTTP authentication enforcement is intentionally not enabled in this phase.

## Phase 6.2.0 — 全站 API 认证保护
- Require active Session for application APIs except health and authentication bootstrap endpoints.
- Restrict `/api/admin/*` to administrator role.
- Require session-bound CSRF tokens for state-changing API methods.
- Automatically attach CSRF tokens to same-origin frontend mutations.
- Keep GTB Service Token independent.
