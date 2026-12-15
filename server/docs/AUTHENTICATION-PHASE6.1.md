# ComicBox Phase 6.1 — 登录与 Session

## 范围

本阶段在 Phase 6.0 认证表和 Argon2id 密码基础上，增加登录 API、服务端 Session、CSRF 校验、登录界面与退出登录。此阶段尚不对全部业务 API 实施强制认证；全站 API 保护属于 Phase 6.2，部署后不得将 Phase 6.1 单独视为完整安全边界。

## API

- `GET /api/auth/me`：返回当前 Session 状态及用户基本信息。
- `POST /api/auth/login`：验证账号密码并创建服务端 Session。
- `POST /api/auth/logout`：验证 CSRF 并撤销当前 Session。

## Cookie 与 Session

- Session Cookie：`comicbox_session`，HttpOnly、SameSite=Lax、Path=/。
- HTTPS 请求（包括可信反向代理传入 `X-Forwarded-Proto: https`）使用 Secure Cookie。
- CSRF Cookie：`comicbox_csrf`，供同源客户端读取并放入 `X-CSRF-Token` 请求头。
- Session 数据库只保存 Session Token 与 CSRF Token 的 SHA-256 摘要，不保存原始 Token。
- 绝对有效期 7 天；空闲超时 30 分钟。
- CLI 密码重置会撤销该用户的所有 Session。

## 登录防护

- 账号不存在、密码错误或账号停用统一返回“用户名或密码错误”。
- 单个直接客户端 IP 15 分钟内累计 10 次失败后暂时限流。
- 记录登录成功、失败与退出事件；不记录密码或原始 Token。
- 退出登录必须通过 CSRF 校验。

## 前端行为

- 未登录时显示登录界面；登录成功后显示 ComicBox。
- 登录前不启动漫画库加载请求。
- 顶部显示当前用户名和退出登录按钮。
- 用户名写入 DOM 时使用 `textContent`。

## 未包含内容（Phase 6.2）

- 尚未为所有漫画、图片、封面、阅读进度和后台 API 添加服务端认证依赖。
- 不能仅依靠前端登录遮罩保护数据。
- 不改变 GTB 自身登录方式，也不替代 CBWeb 到 GTB 的 Service Token。

## 自动化测试

新增登录成功/失败、`/me`、退出、CSRF 拒绝、空闲超时测试。
