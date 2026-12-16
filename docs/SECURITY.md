# 安全边界与凭据管理

## 1. CBWeb 管理端访问

`ADMIN-AUTH-REMOVAL.md` 记录当前构建已移除 ComicBox 应用层管理员认证，包括管理员登录、会话中间件及相关登录/登出/改密接口。

因此：

- `/api/admin/*` 不具备应用层管理员登录门禁。
- CBWeb 管理端端口应限制在可信 LAN、防火墙或受控反向代理范围内。
- 不要将 8780 直接暴露到公网。
- 如果部署环境无法保证网络访问边界，应先增加适当的外部访问控制。

## 2. GTB 管理端访问

- GTB 保留自己的管理网页和登录系统。
- GTB 管理网页仅允许 LAN 访问。
- 不要将 8781 暴露到 WAN 或 Cloudflare Tunnel。
- CBWeb 与 GTB 的服务间认证使用独立 Service Token，不等同于 GTB 管理员网页登录密码。

## 3. Service Token 存储

原集成记录说明：

- Token 在 CBWeb 服务端使用 AES-256-GCM 加密存储。
- 加密密钥文件路径：`/data/security/gtb-token.key`。
- 密钥为持久化的 32 字节密钥，文件权限记录为 `0600`。
- GTB Token 不应由连接状态接口回传，也不应写入浏览器 `localStorage`。
- 浏览器提交 Token 用于配对后，后续 GTB API 请求应由 CBWeb 后端发起。

## 4. 备份与恢复

必须同时备份：

- `/data/comicbox-server.sqlite3`
- `/data/security/gtb-token.key`

数据库保存加密后的 GTB Token；密钥用于解密。若丢失密钥，已保存 Token 将无法解密，需要重新配对。

不要：
- 将密钥提交到公共 Git 仓库。
- 将密钥烘焙进 Docker 镜像。
- 单独恢复数据库而丢弃对应密钥。
- 未确认数据卷用途就删除 Docker volumes。

## 5. 网络原则

- CBWeb 到 GTB 的 API 通信使用受控内部网络。
- 浏览器不直接持有 GTB Service Token。
- GTB 管理网页仅限 LAN。
- CBWeb 管理端仅限可信 LAN 或等效访问控制。


## Phase 6.2 API authentication enforcement

- All `/api/*` endpoints require a valid ComicBox server-side session except `/api/health`, `/api/auth/login`, and `/api/auth/me`.
- All `/api/admin/*` endpoints additionally require the `administrator` role.
- State-changing API methods require a session-bound `X-CSRF-Token`.
- Public static assets are intentionally available so the login screen can load before authentication.
- GTB service-to-service requests continue to use the independent `X-GTB-Service-Token`; browser sessions are not a replacement.
