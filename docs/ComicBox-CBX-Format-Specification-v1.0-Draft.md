# ComicBox CBX 文件格式规范

**版本：** CBX Format Specification 1.0  
**状态：** Source-Verified Draft（基于 GTB 源码核实的规范草案，待双方实现验收后冻结）  
**规范对象：** GalleryToCbxWeb（GTB）生成端、ComicBox 扫描与解析端  
**核查源码：** `GalleryToCbxWeb-main.zip`，`Program.cs` 中 `Package()`、`BuildManifest()`、`Validate()` 及图片处理实现  
**样本依据：** 用户提供的 GTB 实际生成 CBX 样本

---

## 1. 目的与范围

CBX 是以 ZIP 归档作为容器、以 `manifest.json` 和 `index.json` 描述漫画元数据及页面映射的漫画文件格式。文件扩展名为 `.cbx`。

本规范用于统一 GTB 的 CBX 生成行为和 ComicBox 的扫描、解析、索引及阅读行为。

本文严格区分三类信息：

- **GTB 已实现：** 已在本次检查的 GTB 源码中找到明确实现依据。
- **ComicBox 解析要求：** 为确保兼容性、安全性和数据完整性，规范要求 ComicBox 实现；不代表当前 GTB 已实现同样的校验。
- **建议/待确认：** 源码或样本不足以确定为既有格式行为，需在实现验收前确认。

除非明确标注为 GTB 已实现，否则不得把本规范中的解析安全要求描述成 GTB 当前已有功能。

## 2. CBX 容器结构

### 2.1 标准结构

GTB 当前生成的 CBX 结构如下：

```text
<comic-name>.cbx
├── manifest.json
├── index.json
├── cover.jpg          （可选）
└── pages/
    ├── 000001.<ext>
    ├── 000002.<ext>
    ├── 000003.<ext>
    └── ...
```

### 2.2 根目录成员

| ZIP 路径 | GTB 生成行为 | ComicBox 解析要求 |
|---|---|---|
| `manifest.json` | 必定写入 | 必需；缺失则 CBX 无效 |
| `index.json` | 必定写入 | 必需；缺失则 CBX 无效 |
| `cover.jpg` | 成功生成封面时写入；失败时省略 | 可选；缺失不得导致整本漫画解析失败 |
| `pages/` 下页面成员 | 按页面写入 | 必须与 `index.json.pages[].path` 一一对应 |

封面不是页面索引中的自动页面。只有当某个页面也明确出现在 `index.json.pages` 中时，它才计入页面数。

### 2.3 ZIP 压缩方式

GTB 当前使用：

| 成员 | ZIP 压缩方式 |
|---|---|
| `manifest.json` | Deflate / Optimal |
| `index.json` | Deflate / Optimal |
| `cover.jpg` | Stored / NoCompression |
| `pages/*` | Stored / NoCompression |

ComicBox 不得依赖 ZIP 成员的排列顺序或压缩方式来决定页面顺序或页面格式。

## 3. 页面文件规则

### 3.1 支持的页面格式

GTB 当前从下载文件扩展名识别以下格式：

- `jpg`
- `png`
- `gif`
- `webp`

扩展名 `jpeg` 会规范化为 `jpg`。GTB 的实际打包扩展名取自处理后的页面文件扩展名。

### 3.2 页面路径和命名

GTB 当前使用六位十进制、从 1 开始、左侧补零的页面命名规则：

```text
pages/{number:06d}.{ext}
```

例如：

```text
pages/000001.webp
pages/000002.jpg
pages/000003.png
```

此命名方式是 GTB 当前生成规则。ComicBox 解析时必须以 `index.json` 中的 `number` 和 `path` 为准，不得仅靠文件名排序推断阅读顺序。

### 3.3 页面内容

GTB 在打包前检查每一页的源文件是否存在，并读取图像宽度、高度和动画标记。打包后会比较归档页面与源文件的长度及 SHA-256，以验证写入内容与源文件一致。

上述 SHA-256 比较是 GTB 打包后的内部完整性校验，不代表 CBX 文件内保存了每页 SHA-256 字段。

## 4. manifest.json

### 4.1 GTB 当前生成字段

GTB `BuildManifest()` 当前生成以下字段：

| 字段 | GTB 输出类型/行为 | 说明 |
|---|---|---|
| `format` | string，固定 `CBX` | 格式标识 |
| `schema_version` | integer，固定 `1` | manifest 结构版本 |
| `comic_id` | string，UUID | 每次打包生成新的 UUID |
| `display_name` | string | 漫画标题 |
| `title` | string | 漫画标题 |
| `series` | string，当前为空字符串 | 系列名称 |
| `custom_name` | string | 当前与标题相同 |
| `number` | string，当前为空字符串 | 编号 |
| `summary` | string，当前为空字符串 | 简介 |
| `writer` | string | 从 `artist:` 标签汇总 |
| `source` | string | 来源 URL |
| `date` | string，`YYYY-MM-DD` | 来源日期；无法提取时使用生成日期 |
| `language_iso` | string | 语言代码；无法映射时为空字符串 |
| `image_formats` | array[string] | 本文件实际页面扩展名去重列表 |
| `age_rating` | string，当前为 `18+` | 分级 |
| `black_and_white` | null | 当前 GTB 输出 null |
| `reading_direction` | string，当前为 `rtl` | 阅读方向 |
| `page_count` | integer | 页面数量 |
| `characters` | array | 从 `character:` 标签提取 |
| `genres` | array[string] | 分类；无分类时为空数组 |
| `tags` | array[string] | 过滤 artist、character、language 前缀后的标签 |
| `web` | string | 当前与 `source` 相同 |
| `created_at` | string | UTC 时间，ISO 8601 格式 |
| `updated_at` | string | 当前与 `created_at` 相同 |

注意：上表记录的是本次源码中 GTB 的实际生成行为。部分字段目前为空、固定值或 null，不代表这些值是所有 CBX 生产者都必须采用的唯一业务值。

### 4.2 版本规则

- `format` 必须为字符串 `CBX`。
- 当前 GTB 生成 `schema_version: 1`。
- `schema_version` 用于标识 `manifest.json` 的结构版本。
- ComicBox 遇到不支持的版本时，应将该文件标记为不支持的格式版本，并保留该漫画之前成功建立的索引。
- 未来若改变现有字段含义、类型或必需性，应提升 `schema_version`；纯新增且不破坏旧解析器的可选字段可在兼容性评估后处理。

最后两条属于规范兼容性要求，不是 GTB 当前代码中已实现的版本协商机制。

## 5. index.json

### 5.1 顶层结构

GTB 当前生成结构：

```json
{
  "index_version": 1,
  "pages": [
    {
      "number": 1,
      "path": "pages/000001.webp",
      "original_name": "001.jpg",
      "format": "webp",
      "width": 1280,
      "height": 1810,
      "size": 105290,
      "animated": false
    }
  ]
}
```

以上数值仅为结构示例，不是固定值。

### 5.2 页面字段

| 字段 | 类型 | 含义 |
|---|---|---|
| `number` | integer | 从 1 开始的阅读页序号 |
| `path` | string | ZIP 内页面图像的相对路径 |
| `original_name` | string | 转换/处理前保留的来源文件名 |
| `format` | string | 页面图像格式扩展名，如 `jpg`、`png`、`gif`、`webp` |
| `width` | integer | 图像宽度，像素 |
| `height` | integer | 图像高度，像素 |
| `size` | integer | 页面文件字节数；GTB 写入源页面文件长度 |
| `animated` | boolean | 是否为动画图像 |

### 5.3 页面索引语义

`index.json` 是 CBX 内部页面顺序及成员路径映射的权威索引：

- 阅读顺序按 `number` 决定。
- `path` 指向 ZIP 内真实成员。
- `original_name` 仅用于保留来源名称，不是 ZIP 内成员路径。
- `manifest.json.page_count` 应与 `index.json.pages` 数量一致。
- 当前 GTB 按 1 到 N 连续编号生成页面。
- GTB 当前生成 `index_version: 1`。

**重要：** 本次检查的 GTB `Validate()` 会读取 `pages`，但没有显式检查 `index_version` 的值。因此，`index_version` 的版本兼容校验仍需由 ComicBox 解析端落实，并建议后续补入 GTB 自检。

### 5.4 页面路径必须同步更新

若 ZIP 成员从：

```text
pages/000012.webp
```

改名为：

```text
pages/renamed.webp
```

则必须同步把对应页面记录的 `path` 更新为 `pages/renamed.webp`。

如果只修改 ZIP 成员名称而不更新 `path`：

- ZIP 容器本身仍可能完全有效；
- `index.json` 仍指向旧成员；
- 页面映射失效；
- ComicBox 应报告页面路径引用错误，而不是笼统报告 ZIP 损坏。

只修改 `original_name` 不构成 ZIP 成员重命名，也不应改变页面实际读取路径。

## 6. 封面规则

GTB 通过第一页生成封面，成功时写入根目录 `cover.jpg`；生成失败时会记录日志并继续打包，不写入 `cover.jpg`。

因此：

- `cover.jpg` 是可选成员，不是 CBX 有效性的必要条件。
- `cover.jpg` 不自动计入 `page_count`。
- ComicBox 可以在没有封面时使用第一页作为界面临时封面，但不得因此修改原始 CBX。
- 若封面存在但无法解码，建议记录封面警告并继续解析页面；是否允许此行为属于 ComicBox 解析策略，不是 GTB 当前校验行为。

## 7. ZIP 与路径安全要求（ComicBox 解析端规范）

以下为 ComicBox 必须落实的解析安全要求，不应误称为 GTB 当前 `Validate()` 已全部实现：

1. 将 CBX 视为不可信 ZIP 输入。
2. 拒绝绝对路径、盘符路径、UNC 路径及包含 `..` 路径段的页面路径。
3. 拒绝反斜杠路径或规范化后可能越出归档根目录的路径。
4. 页面 `path` 必须唯一，并且必须精确对应 ZIP 中存在的成员。
5. 页面路径不得指向 `manifest.json`、`index.json` 或 `cover.jpg`。
6. 对 ZIP 成员总数、单成员解压大小和总解压大小设置合理上限，防止 ZIP bomb。
7. 对重复 ZIP 成员名采取拒绝策略，避免不同 ZIP 库选择不同成员。
8. JSON 应按 UTF-8 解析；无效 JSON 应报告结构错误。
9. 检查页面真实图像数据能否解码，并读取实际宽高；与索引元数据不一致时至少记录明确警告，建议按无效页面处理。
10. 所有解析失败均不得覆盖或清除该漫画上一次成功建立的索引。

GTB 当前 `Validate()` 已检查页面路径以 `pages/` 开头，并拒绝包含 `..`、反斜杠和以 `/` 开头的路径；也检查成员存在。该检查尚不能等同于本节完整的路径规范化与 ZIP 安全要求。

## 8. GTB 当前打包校验与差距

### 8.1 已由 GTB 源码实现

| 校验项 | 当前实现情况 |
|---|---|
| 源页面文件存在 | 是，打包前逐页检查 |
| 写入 `manifest.json`、`index.json` | 是 |
| `format == CBX` | 是 |
| `schema_version == 1` | 是 |
| `comic_id` 为有效 UUID | 是 |
| `pages` 非空 | 是 |
| `page_count` 与页面数量一致 | 是 |
| 页码从 1 连续递增 | 是 |
| 页面路径以 `pages/` 开头 | 是 |
| 拒绝 `..`、反斜杠、以 `/` 开头的页面路径 | 是 |
| 页面路径对应的 ZIP 成员存在 | 是 |
| 归档页面长度与源文件一致 | 是 |
| 归档页面与源文件 SHA-256 一致 | 是 |

### 8.2 当前 GTB 校验未明确实现

| 校验项 | 当前源码情况 |
|---|---|
| 检查 `index_version` 是否为 1 | 未见显式检查 |
| 检查 `number` 是否重复（独立于连续序号检查） | 连续递增检查可排除重复，但不是单独规则 |
| 检查重复 ZIP 成员名 | 未见显式检查 |
| 检查 ZIP 成员总数、解压大小上限 | 未见显式检查 |
| 完整路径规范化及所有平台路径安全检查 | 未见完整实现 |
| 对归档中的每张图片重新解码 | `Validate()` 未见；打包前对源图片读取图像信息 |
| 比对 `width`、`height`、`format`、`animated` 元数据与归档内容 | `Validate()` 未见显式比对 |
| 检查封面是否可解码 | `Validate()` 未见显式检查 |

此表是源码审查结果，不表示这些校验在其他模块或未来版本中永远不存在。

## 9. ComicBox 解析流程要求

建议 ComicBox 按以下顺序处理：

1. 确认文件可作为 ZIP 打开。
2. 检查 `manifest.json` 和 `index.json` 存在且成员名无歧义。
3. 解析 manifest，验证 `format` 和受支持的 `schema_version`。
4. 解析 index，验证受支持的 `index_version`。
5. 验证 `pages` 为有效数组且非空。
6. 验证 `manifest.page_count == pages.length`。
7. 验证 `number` 唯一并从 1 连续递增。
8. 验证每个 `path` 安全、唯一且对应实际 ZIP 成员。
9. 验证页面格式、文件大小及图像数据；读取实际图像尺寸。
10. 校验成功后，在事务中更新漫画元数据和页面索引。
11. 全部成功后提交；任何关键校验失败则回滚本次更新并保留上一次成功索引。

对于 `cover.jpg`，按第 6 节可选规则处理，不应因缺少封面导致整本漫画失败。

## 10. 错误分类（ComicBox 建议采用稳定错误代码）

| 错误代码 | 含义 | 建议处理 |
|---|---|---|
| `ZIP_INVALID` | 文件不是有效 ZIP 或 ZIP 结构损坏 | 解析失败，保留旧索引 |
| `ZIP_DUPLICATE_ENTRY` | ZIP 中存在重复成员名 | 解析失败，保留旧索引 |
| `ZIP_LIMIT_EXCEEDED` | 成员数量或解压大小超过限制 | 解析失败，保留旧索引 |
| `MANIFEST_MISSING` | 缺少 `manifest.json` | 解析失败，保留旧索引 |
| `MANIFEST_INVALID` | manifest JSON 或必需字段无效 | 解析失败，保留旧索引 |
| `CBX_SCHEMA_UNSUPPORTED` | schema 版本不支持 | 解析失败，保留旧索引 |
| `INDEX_MISSING` | 缺少 `index.json` | 解析失败，保留旧索引 |
| `INDEX_INVALID` | index JSON、页数或页码结构无效 | 解析失败，保留旧索引 |
| `CBX_INDEX_UNSUPPORTED` | index 版本不支持 | 解析失败，保留旧索引 |
| `PAGE_PATH_INVALID` | 页面路径不安全、重复或引用不存在成员 | 解析失败，保留旧索引 |
| `PAGE_IMAGE_INVALID` | 页面图像无法解码或实际内容无效 | 解析失败，保留旧索引 |
| `PAGE_METADATA_MISMATCH` | 页面尺寸、格式或大小与索引元数据不一致 | 按实现策略拒绝或警告；建议拒绝更新索引 |
| `COVER_INVALID` | 封面损坏或无法解码 | 记录警告；页面有效时允许继续 |

错误代码是 ComicBox 端建议的稳定接口，GTB 当前未实现这一套统一错误代码。

## 11. 与增量扫描的关系

- CBX 文件内容发生变化时，应重新读取并校验 manifest、index 和页面映射。
- 文件名、大小和修改时间可用于快速判断，但不能作为内容一致性的最终依据。
- 可使用整个 CBX 文件 SHA-256 判断内容是否变化。
- 解析成功后，应原子更新数据库中的漫画元数据和页面索引。
- 解析失败时，应保留最后一次成功索引，不得因一次坏文件扫描而删除旧漫画记录或页面数据。
- 错误记录应包含文件路径、错误代码、具体原因、任务 ID 和发生时间。
- 修复文件后再次扫描，应能重新解析并清除或更新该文件当前错误状态；历史错误日志是否保留由日志策略决定。

## 12. 兼容性与冻结条件

本文件目前是基于指定 GTB 源码和真实样本形成的 **Source-Verified Draft**，不是已经完成跨项目验收的最终冻结版。

冻结 CBX Format Specification 1.0 前，至少完成：

1. GTB 生成一个包含多种支持图片格式的 CBX，并通过 GTB 自身打包校验。
2. ComicBox 能正确读取 manifest、index、封面（有/无）和全部页面。
3. 对页面成员改名但不更新 `index.json.path`，ComicBox 返回 `PAGE_PATH_INVALID`，且保留旧索引。
4. 同步更新页面成员路径和 `index.json.path` 后，ComicBox 能正常读取。
5. 对非 ZIP、缺少 JSON、无效 JSON、页数不匹配、重复页码、缺失页面成员和损坏图片进行错误处理测试。
6. 增量扫描确认解析失败不会破坏旧索引，修复后能够恢复正常。

完成上述验收后，才将状态从 `Source-Verified Draft` 改为 `Final / Frozen`。

---

## 附录 A：本次源码审查定位

本次审查对象为用户上传的 `GalleryToCbxWeb-main.zip`，主要依据：

- `Program.cs`：`Package()`，构造页面文件、manifest、index 并写入 ZIP。
- `Program.cs`：`BuildManifest()`，构造 manifest 字段。
- `Program.cs`：`Validate()`，打包后检查 ZIP、JSON、页码、路径、成员长度和 SHA-256。
- `Program.cs`：图片格式识别及 `ImageInfo` 相关实现。

本次工作为静态源码审查和规范文档修订；不代表已经执行 .NET 编译、GTB 容器运行测试、ComicBox 自动化测试或 iStoreOS 实机验收。
