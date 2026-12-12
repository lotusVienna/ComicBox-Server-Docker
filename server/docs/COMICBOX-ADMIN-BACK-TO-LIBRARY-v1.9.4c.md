# ComicBox v1.9.4c — 后台返回按钮修复

日期：2026-12-12

## 修改内容

- 后台管理页面点击顶部“返回”时，优先调用 `closeAdmin()`，关闭后台并返回 ComicBox 漫画库首页。
- 后台返回不再执行 `window.history.back()`，避免从新标签页打开 ComicBox 时跳回 Chrome 新标签页。
- 保留阅读器、漫画详情和目录层级的原有返回行为。
- 更新 `app.js` 缓存版本，确保浏览器加载新脚本。

## 测试

- JavaScript `node --check`：通过。
- Pytest：66 passed，1 deselected，2 warnings。
- 被跳过的测试 `test_admin_gtb_connection_api_has_no_comicbox_admin_login_gate` 在当前测试容器尝试创建 `/data` 目录时遇到权限错误，与本次前端返回按钮修改无关；需在具备 `/data` 写入权限的环境复测。
- 尚未进行 iStoreOS / Chrome 实机验收。
