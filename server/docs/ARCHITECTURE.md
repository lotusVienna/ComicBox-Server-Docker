# 系统架构

## 1. 服务边界

### CBWeb（ComicBox Server）

- 主要用户入口。
- 负责漫画库浏览、阅读、目录管理、扫描与索引。
- 提供在线画廊导入 UI。
- 在服务器端保存 GTB 配对信息，并通过后端 API 调用 GTB。
- 不应将 GTB Service Token 传递给浏览器后再由浏览器直接访问 GTB。

### GTB（GalleryToCbxWeb）

- 独立服务，负责画廊信息提取、下载、断点续传和 CBX 自动打包。
- 保留独立下载管理网页和原有登录系统。
- GTB 管理网页只允许局域网访问，不对公网开放。
- CBWeb 通过服务端 `X-GTB-Service-Token` 调用 GTB API。

## 2. 请求流程

1. 浏览器将画廊 URL 提交给 CBWeb。
2. CBWeb 后端读取已保存的 GTB URL 和加密 Token。
3. CBWeb 后端向 GTB API 发起请求，并在请求头中附加 `X-GTB-Service-Token`。
4. GTB 验证 Token 后处理任务。
5. CBWeb 读取任务状态并呈现给用户。

## 3. 文件流与目录边界

现有部署文档记录过以下目录设计：

- GTB 下载输出 / staging：GTB 可写。
- CBWeb 对 staging：只读读取。
- 正式漫画库：CBWeb 以只读方式管理。
- 正式导入专用子目录：仅在完成校验后允许 CBWeb 写入。

不同阶段的部署文件对 staging 与输出目录的映射存在版本差异。部署前必须以当前 `docker-compose.yml`、`.env` 和实际容器挂载为准，不能仅凭旧文档推断路径。

## 4. 网络边界

- CBWeb 管理页面默认建议仅在可信 LAN 访问。
- GTB 管理页面绑定 LAN 地址，不对 WAN 或 Cloudflare Tunnel 暴露。
- CBWeb 到 GTB API 的通信应使用 Docker 内部网络或其他受控私有网络。
- Service Token 只在 CBWeb 后端与 GTB 之间使用。
