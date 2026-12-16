# ComicBox Phase 6.2 — 全站 API 认证保护

- 除 `/api/health`、`/api/auth/login`、`/api/auth/me` 外，所有 `/api/*` 路由要求有效服务端 Session。
- `/api/admin/*` 仅允许 administrator 角色。
- POST/PUT/PATCH/DELETE 等状态变更请求必须提供当前 Session 对应的 `X-CSRF-Token`。
- 未登录返回 401；权限不足或 CSRF 无效返回 403。
- HTML/JS/CSS/图标静态资源保持可公开加载，业务 API 数据不公开。
- GTB 调用继续使用独立 `X-GTB-Service-Token`，不以浏览器 Session 替代。
- 不修改认证表结构，不重建 lotus 用户，不修改漫画索引、阅读进度或 GTB 密钥。
