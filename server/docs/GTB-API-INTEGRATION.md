# GTB API 与 Service Token 集成

## 1. 集成方式

- 浏览器只与 CBWeb 通信。
- CBWeb 后端使用已保存的 Service Token 调用 GTB。
- 请求头使用 `X-GTB-Service-Token`。
- Token 不应从连接状态 API 回传，不应保存到浏览器 `localStorage`，也不应在保存后重新显示明文。
- 画廊业务请求要求先完成显式配对；断开配对后应拒绝继续使用旧凭据或未授权的环境变量回退。

## 2. 已记录使用的 API 路由

原 v1 集成记录列出的路由：

| 方法 | 路由 | 用途 |
|---|---|---|
| GET | `/api/v1/health` | Token 鉴权健康检查 / 配对测试 |
| GET | `/api/v1/state` | 获取 GTB 状态与任务/设置展示数据 |
| GET | `/api/v1/info` | 能力发现预留；原记录称尚未消费 |
| POST | `/api/v1/jobs` | 创建下载任务 |
| POST | `/api/v1/jobs/{id}/pause` | 暂停任务 |
| POST | `/api/v1/jobs/{id}/resume` | 恢复任务 |
| POST | `/api/v1/jobs/{id}/remove` | 移除任务 |
| GET / POST | `/api/v1/settings` | 读取 / 更新设置；ComicBox 后续 UI 记录改为只读展示 GTB 设置 |

请求应由 CBWeb 后端发送，并携带 `X-GTB-Service-Token`。

## 3. 尚未由随附 API 手册确认的部分

原 v1 集成记录明确指出：

- 提供的 GTB API v1 手册没有记录 `/api/dirs` 和 `/api/mkdir`，因此目录列表与目录创建功能不能据此认定为 v1 已验证接口。
- 手册没有说明 `/api/v1/state`、`/api/v1/jobs`、`/api/v1/settings` 的完整 JSON schema。
- 当时保留的请求/响应字段映射仍需通过真实 GTB v7 环境进行 smoke test。

因此，本文件不补写未经手册确认的请求体、响应字段或错误码。实施或修改接口时，应以当前 GTB API 手册和实际服务响应为准。

## 4. 配对与状态行为

原集成记录包含以下行为：

- 测试连接：向 GTB `/api/v1/health` 发起带 Token 的请求。
- 验证并保存：只有连接验证成功后才持久化凭据。
- 状态读取：返回是否已配对、服务地址等非敏感元数据，不返回 Token。
- 断开连接：清除已保存的配对凭据，并让后续业务请求 fail closed。
- 保存后刷新：重新读取配对状态和 GTB gallery state，避免 UI 显示旧连接状态。

## 5. GTB 设置的归属

v1.3 集成记录明确了：

- GTB 的输出目录由 GTB 自己设置。
- ComicBox 不再提供输出目录编辑框或目录选择器。
- ComicBox 的设置预览只读读取 GTB 的输出目录、图片间隔、限流后自动继续、临时文件清理策略。
- 添加任务时不应再向 GTB 发送 ComicBox 侧的旧输出路径或过期设置。
- GTB 原始保存路径与 CBWeb 内部映射路径是不同概念，不应混为一谈。

## 6. 真实环境验收清单

- 使用错误 Token 请求 health，确认鉴权失败。
- 使用正确 Token 请求 health，确认成功。
- 完成配对并刷新 CBWeb，确认配对状态保持。
- 检查状态接口不返回 Token 明文。
- 断开配对后，确认业务请求不再使用旧 Token。
- 创建任务、读取状态、暂停、恢复和移除任务。
- 对 `/api/dirs`、`/api/mkdir` 单独确认 GTB 当前版本是否支持。
- 验证 GTB 设置展示与 GTB 管理页面一致。
