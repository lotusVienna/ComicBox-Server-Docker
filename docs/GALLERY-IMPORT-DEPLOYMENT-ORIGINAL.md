# Gallery Import 双服务部署检查

## 必需环境变量

- `COMICBOX_GALLERY_STAGING_ROOT=/staging`（Compose 已设置）
- `COMICBOX_GALLERY_IMPORT_ROOT=/library/ComicBox-Imports`（Compose 已设置）
- `COMICBOX_GTB_URL=http://gtb:8781`（Compose 已设置）
- `COMICBOX_GTB_SERVICE_TOKEN`（来自 `.env`）
- GTB 的 `GTB_SERVICE_TOKEN` 必须与 CBWeb 的值完全一致。

## 容器挂载

| 服务 | 路径 | 权限 | 用途 |
|---|---|---|---|
| CBWeb | `/library` | RO | 正式漫画库 |
| CBWeb | `/library/ComicBox-Imports` | RW | 经过 CBWeb 验证后正式导入 |
| CBWeb | `/staging` | RO | 读取 GTB 完成的临时 CBX |
| GTB | `/staging` | RW | 下载任务、断点数据、待验收 CBX |
| GTB | `/config` | RW | 下载设置 |

GTB 不挂载 `/library`，因此无法直接改动正式漫画库。

## 首次验收

1. `docker compose config` 检查 Compose 展开结果。
2. `docker compose pull && docker compose up -d`。
3. `docker compose ps` 确认两个容器健康。
4. 在容器网络中无 Token 请求 GTB API，应返回 401。
5. 使用 CBWeb Gallery Import 页面提交测试任务。
6. 检查 GTB staging 出现 `.work` 和 CBX 文件。
7. 完成任务后检查 CBWeb 是否验证并复制到 `ComicBox-Imports`。
8. 检查 CBWeb 是否触发漫画库刷新。
9. 重启 GTB，检查未完成任务是否恢复。
10. 停止 GTB，确认 CBWeb 阅读和漫画管理仍可用。


## GTB 独立管理网页（已恢复）

GTB 管理网页通过 `GTB_LAN_BIND_IP` 绑定 iStoreOS 的 LAN IPv4 地址，访问 `http://<LAN-IP>:8781/`，使用 `GTB_APP_PASSWORD` 登录。不要将 8781 暴露到 WAN 或 Cloudflare Tunnel。CBWeb 后端继续使用 `GTB_SERVICE_TOKEN` 调用内部 API。
