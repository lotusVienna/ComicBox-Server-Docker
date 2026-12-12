# 部署与验收

本文整合原 `README.md` 与 `GALLERY-IMPORT-DEPLOYMENT.md` 中的部署信息。实际运行参数应以当前 Compose 和 `.env` 为准。

## 1. 必需配置项

原部署记录列出的变量：

| 变量 | 用途 |
|---|---|
| `COMICBOX_GALLERY_STAGING_ROOT` | CBWeb 读取 GTB staging 的容器内路径，记录值为 `/staging` |
| `COMICBOX_GALLERY_IMPORT_ROOT` | 正式导入目录，记录值为 `/library/ComicBox-Imports` |
| `COMICBOX_GTB_URL` | CBWeb 后端访问 GTB 的地址，记录值为 `http://gtb:8781` |
| `COMICBOX_GTB_SERVICE_TOKEN` | CBWeb 后端使用的 GTB Service Token |
| `GTB_SERVICE_TOKEN` | GTB API 校验使用的 Token，必须与 CBWeb 配置一致 |

注意：变量名和默认值来自随附部署文档，不代表所有历史 Compose 版本都使用完全相同的配置。部署前请核对 `.env.example` 与 Compose。

## 2. 历史部署目录设计

原部署检查文档记录的挂载：

| 服务 | 容器路径 | 权限 | 用途 |
|---|---|---|---|
| CBWeb | `/library` | RO | 正式漫画库 |
| CBWeb | `/library/ComicBox-Imports` | RW | 校验后正式导入 |
| CBWeb | `/staging` | RO | 读取 GTB 临时 CBX |
| GTB | `/staging` | RW | 下载任务、断点数据、待验收 CBX |
| GTB | `/config` | RW | 下载设置 |

GTB 不应直接挂载整个正式漫画库。请以当前 Compose 的实际 volume 配置为最终依据。

## 3. GTB 独立管理网页

- GTB 管理网页由 GTB 自身提供，保留原登录系统。
- 原部署文档记录通过 `GTB_LAN_BIND_IP` 绑定 iStoreOS 的 LAN IPv4 地址。
- 原访问形式为 `http://<LAN-IP>:8781/`，并记录使用 `GTB_APP_PASSWORD` 登录。
- 8781 不应暴露到 WAN 或 Cloudflare Tunnel。
- CBWeb 后端继续使用 `GTB_SERVICE_TOKEN` 调用 GTB API。

上述变量和访问方式需与当前 GTB 版本配置核对。

## 4. 首次部署验收

1. 执行 `docker compose config`，检查 Compose 展开结果。
2. 执行 `docker compose pull && docker compose up -d`。
3. 执行 `docker compose ps`，检查服务状态。
4. 在受控网络中验证无 Token 的 GTB API 请求被拒绝。
5. 在 CBWeb 在线画廊导入页面提交测试任务。
6. 检查 GTB 下载任务与输出文件。
7. 检查 CBWeb 是否能读取并处理完成的 CBX。
8. 检查正式导入目录与漫画库索引刷新。
9. 重启 GTB，验证未完成任务的恢复行为。
10. 暂停 GTB，确认 CBWeb 的漫画浏览、管理和阅读仍可使用。

## 5. 更新与备份

更新前备份持久化数据。CBWeb 数据库与 GTB Token 加密密钥必须成对备份，详见 `SECURITY.md`。

原 README 记录的更新命令：

```sh
docker compose pull
docker compose up -d
```

不要在未确认 volume 作用范围前执行 `docker compose down -v`，也不要对漫画库目录进行无差别递归 `chown`。
