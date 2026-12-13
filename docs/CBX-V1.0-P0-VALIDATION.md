# CBX v1.0 P0 校验修复记录

日期：2026-12-13

## 本次修改

- `server/app/library.py`
  - 增加 ZIP 重复成员名检查。
  - 增加 ZIP 单成员及总解压大小限制（默认分别为 256 MiB、2 GiB）。
  - CBX 解析严格检查 `index_version == 1`。
  - 严格检查 `manifest.page_count` 为整数且与页面数量一致。
  - 严格检查页面 number 为整数，并要求从 1 开始连续递增。
  - 拒绝重复页面路径。
  - 强化页面路径规范化与路径穿越检查。
  - CBX 扫描和读取页面前执行 ZIP CRC 完整性检查。
- `server/app/cbx_metadata.py`
  - 元数据修改前、临时归档验证和最终归档验证统一使用 ZIP 成员重复检查及资源限制。
- `server/tests/test_library.py`
  - 增加索引版本、页码、重复页面路径、路径安全、重复 ZIP 成员、ZIP 成员大小限制回归测试。
- `server/tests/test_identity.py`
  - 补齐符合 CBX v1.0 的 `index_version` 测试夹具。

## 测试结果

执行命令：

```bash
cd server
PYTHONPATH=. pytest -q
```

结果：

```text
101 passed, 3 warnings in 1.12s
```

另外：
- Python `compileall`：通过。
- GTB 实际 CBX 样本：解析成功，50 页。
- 非 ZIP 的无效 CBX 测试文件：被拒绝，返回 `BadZipFile`。

## 说明与限制

- 3 条 warning：2 条 FastAPI startup event 弃用警告；1 条测试构造重复 ZIP 成员时 Python zipfile 的预期警告。
- 本次尚未实现图片实际解码、宽高/格式/size 元数据一致性校验（属于后续 P1）。
- 本次尚未在 iStoreOS 或生产 Docker 容器实机验收。
- ZIP CRC 检查会读取归档成员数据，较大的 CBX 会增加扫描 I/O；需要在实际 NAS 上观察耗时。
- 本次未修改 UI、数据库 schema、扫描任务状态机、GTB API 或 Service Token 逻辑。

## P0.1 ZIP expansion limit adjustment

- Previous defaults (256 MiB/member, 2 GiB/archive) incorrectly rejected some existing animated GIF/WebP CBX files.
- New defaults: 1 GiB per ZIP member and 8 GiB total declared expansion.
- ZIP entry count limit remains 20,000.
- Duplicate ZIP member detection, safe CBX page paths, CRC validation, and metadata checks remain enabled.
- Optional environment overrides (integer bytes): `COMICBOX_MAX_ZIP_MEMBER_BYTES` and `COMICBOX_MAX_ZIP_TOTAL_BYTES`.
- Automated regression tests cover acceptance above the former 256 MiB member cap and rejection above the new member/total caps.
- This is a source-level fix only. The six affected production CBX files have not been retested on iStoreOS in this environment.
