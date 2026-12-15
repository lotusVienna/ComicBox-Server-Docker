# ComicBox Server（CBWeb）

ComicBox Web（CBWeb）是漫画库管理与阅读的主要入口，提供漫画库管理、阅读、索引和在线画廊导入界面。在线画廊下载任务由独立的 GalleryToCbxWeb（GTB）服务执行。

## 服务职责

- **CBWeb**：提供 Web UI、漫画库管理、阅读、索引和管理 API；通过服务器端请求调用 GTB API。
- **GTB**：独立下载服务，负责画廊抓取、下载、断点续传和 CBX 打包；保留自己的下载管理网页与登录系统。
- **服务间认证**：CBWeb 后端使用 `X-GTB-Service-Token` 调用 GTB API。Service Token 不应暴露给浏览器或写入客户端代码。
- **管理页面访问**：CBWeb 管理端当前没有应用层管理员登录认证，应限制在可信 LAN / 防火墙范围内。GTB 管理网页使用 GTB 自己的登录系统，并仅允许 LAN 访问。


## Authentication foundation (Phase 6.0)

Phase 6.0 adds the SQLite account/session/audit schema, Argon2id password primitives, and an operator-only CLI for initial administrator creation and password recovery. It does **not** yet enforce HTTP login or protect ComicBox routes; full-site authentication is a later phase. See [Authentication Phase 6.0](docs/AUTHENTICATION-PHASE6.0.md).

## 数据流概览

1. 用户在 CBWeb 的在线画廊导入页面提交画廊 URL。
2. CBWeb 后端使用已保存的 Service Token 请求 GTB。
3. GTB 执行下载、断点续传并生成 CBX。
4. CBWeb 根据部署配置读取 GTB 输出或 staging 文件，完成必要校验后导入漫画库。
5. CBWeb 刷新自身漫画库索引。

> 具体目录映射、读写权限与文件提升流程，以 `docs/DEPLOYMENT.md` 和实际部署的 Compose 配置为准。不同部署版本可能使用不同的 volume 映射。

## 文档导航

- [系统架构](docs/ARCHITECTURE.md)
- [部署与验收](docs/DEPLOYMENT.md)
- [GTB API 与 Token 集成](docs/GTB-API-INTEGRATION.md)
- [安全边界](docs/SECURITY.md)
- [版本变更摘要](docs/CHANGELOG.md)

## 重要提醒

- 不要将 GTB 的 `8781` 管理网页或 CBWeb 的 `8780` 管理端直接暴露到公网。
- 备份 CBWeb SQLite 数据库时，必须同时备份 GTB Token 加密密钥文件。
- 文档中的自动化测试结果来自相应开发记录，不等于 Docker 构建或 iStoreOS 实机验收。


## 系统日志

后台「系统日志」现已接入 SQLite 持久化事件记录，支持等级/分类/关键词/时间筛选、分页、自动刷新、CSV 导出及 90 天历史清理。详细说明见 [docs/SYSTEM-LOGS.md](docs/SYSTEM-LOGS.md)。


### Database restore verification (Phase 3.2)
The database administration page now displays a restore receipt after a successful restore, including the uploaded filename, SQLite integrity and ComicBox schema checks, restored file size, library record counts before/source/after, safety backup name, and verification timestamp. A failed post-restore verification triggers an automatic rollback attempt from the safety backup.
