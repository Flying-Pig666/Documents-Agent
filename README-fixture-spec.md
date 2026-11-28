# Agent 夹具规范卡（fixture spec）

> 适用范围：前端组、后端组、数据与联调组共用。
> 全部夹具为本地固化样例，**支持断网执行，不访问任何外部网络资源**。
> `v01` 内容已按真实业务文档替换（文件名沿用原命名规则），校验以 `hash-manifest.csv` 为准。

## 1. 目录结构

```
agent-fixtures-package/
├── agent-fixtures/           # 7 个基准样例（只读）
│   ├── txt-minimal-v01.txt
│   ├── csv-minimal-v01.csv
│   ├── docx-minimal-v01.docx
│   ├── xlsx-minimal-v01.xlsx
│   ├── pptx-minimal-v01.pptx
│   ├── pdf-minimal-v01.pdf
│   └── png-minimal-v01.png
├── hash-manifest.csv         # 固定哈希清单（SHA-256）
└── verify.ps1                # 一键校验脚本
```

后续扩展目录（需要时新建，不要塞进 `agent-fixtures/`）：

- `badcases/`：异常夹具（损坏、乱码、超大、加密、空文件）
- `export-snapshot/`：后端导出结果基准快照

## 2. 命名规范（强制）

```
[类型]-[用途]-[版本].[后缀]
```

| 段 | 取值 |
| --- | --- |
| 类型 | `txt` / `csv` / `docx` / `xlsx` / `pptx` / `pdf` / `png` |
| 用途 | `minimal`（最小基准）、`long`（长文本）、`broken`（损坏）、`utf8bom` / `gbk`（编码测试） |
| 版本 | `v01`、`v02`…… 两位数字 |

合法：`txt-minimal-v01.txt`、`docx-broken-v01.docx`
禁止：中文名、空格、下划线、`测试文件.docx` 这类随意命名。

## 3. 只读规则

1. `agent-fixtures/` 内的样例**任何人不得直接修改**。
2. 需要调整样例时：复制成新版本文件（`v01` → `v02`），旧件保留，`hash-manifest.csv` 新增一行。
3. 每次清单变更必须提交 Git，提交信息写清：升了哪个夹具、为什么升。
4. 联调 / 回归前**先跑 verify.ps1**，不通过就不测。

## 4. 清单字段说明（hash-manifest.csv）

| 列 | 含义 |
| --- | --- |
| `file_path` | 相对包根的路径，如 `agent-fixtures/txt-minimal-v01.txt` |
| `file_name` | 文件名 |
| `sha256_hash` | 当前文件的 SHA-256（64 位小写十六进制） |
| `file_size` | 字节数 |
| `format` | 编码 / 容器格式 |
| `source` | 来源，统一为本地固化，不联网、不从网络实时拉取 |
| `scale` | 数据规模（多少行、几页、多大） |
| `version` | 版本号 |
| `target` | 该夹具的离线测试定位（测什么） |

## 5. 校验脚本用法

```powershell
# 在本包目录下直接跑
pwsh -File .\verify.ps1

# 指定包根目录
pwsh -File .\verify.ps1 -Root D:\share\agent-fixtures-package
```

返回码：`0` 全部一致 / `1` 有不一致 / `2` 清单缺失或格式错误。
可直接接进 CI 或回归流水线，非 0 即阻断。

## 6. 各夹具的预期定位

| 夹具 | 测什么 |
| --- | --- |
| `txt-minimal-v01.txt` | 文件读取、文本分片、RAG 入库、前端预览 |
| `csv-minimal-v01.csv` | 表格解析、字段抽取、结构化工具调用 |
| `docx-minimal-v01.docx` | docx 解析、文本抽取、文档工具 |
| `xlsx-minimal-v01.xlsx` | 表格解析、单元格读取、导出校验基准 |
| `pptx-minimal-v01.pptx` | PPT 文本抽取、文档解析 |
| `pdf-minimal-v01.pdf` | PDF 文本提取、RAG 检索基准 |
| `png-minimal-v01.png` | 图片上传、前端预览、本地 OCR |

## 7. 新增夹具流程

1. 按命名规范新建文件，内容尽量最小。
2. 在 `hash-manifest.csv` 追加一行，`sha256_hash` 用 `Get-FileHash -Algorithm SHA256` 实算，不要手填。
3. 跑 `verify.ps1`，确认 0 退出。
4. 提交 Git，并在群里通知三组：新增了什么夹具、测什么。
