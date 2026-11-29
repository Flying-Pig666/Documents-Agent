# expected/：预期结果基准（T45 交付物）

> 对应任务：T45（DI1）补齐核心文档固定夹具和预期结果。
> 本目录存的不是夹具本体，而是每个夹具的预期状态、客观解析特征和格式定位器。

## 文件

| 文件 | 作用 |
| --- | --- |
| `_extract.ps1` | 抽取器：normal 格式的客观特征（纯本地，无第三方库） |
| `locators.json` | 格式定位器和 risk 失败位置基线 |
| `build-expected.ps1` | 从 manifest 和 `locators.json` 生成全部确定性基准 |
| `verify-expected.ps1` | 校验全部夹具、预期状态和定位器，返回码 0/1/2 |
| `expected-manifest.csv` | 汇总清单，一行一个夹具，断言和定位器数量展开 |
| `*.expected.json` | 每个夹具一份基准 |

## 用法

```powershell
# 校验（日常回归前跑，或接进 CI）
powershell -NoProfile -File .\data\fixture\expected\verify-expected.ps1

# 夹具内容变更后重新生成基准（会覆盖 json）
powershell -NoProfile -File .\data\fixture\expected\build-expected.ps1
```

返回码：`0` 一致 / `1` 不一致 / `2` 基准缺失。

每份快照包含 `classification`、`expectedOutcome`、`locatorSchemaVersion`、`assertions` 和 `locators`。normal 使用解析断言，risk 使用 `riskCode` 和失败位置定位器。

## 各格式的断言项

| 格式 | 断言项 |
| --- | --- |
| txt / md | 行数、字符数、正文 SHA-256、首行预览 |
| csv | 数据行数、列数、表头名、首行值哈希 |
| docx | 段落数、正文长度、正文 SHA-256、正文预览 |
| xlsx | Sheet 数、Sheet 名、used range、单元格数、共享字符串条数 |
| pptx | 幻灯片数、全部文字长度、文字 SHA-256、文字预览 |
| pdf | 页数、是否含文本算子、是否加密、是否含图片 |
| png | 宽、高、像素格式 |

## 定位器

| 格式 | 必含定位信息 |
| --- | --- |
| txt | 行号、字符区间 |
| csv | 表头行、记录序号、列序号、字符偏移 |
| docx | 段落索引、表格索引、XML 路径 |
| xlsx | Sheet 名、单元格坐标、区域范围 |
| pptx | 幻灯片 ID、形状 ID、备注定位 |
| pdf | 页码、bbox、阅读顺序 |
| md | 标题路径、块序号、源码行号 |
| png | 图像宽高和像素区域 |

## 注意

1. 基准只描述**可复现的客观事实**，不写主观描述文字，也不保存生成时间。
2. 每个夹具与基准必须成对提交；risk 通过 `classification=risk`、`expected_outcome` 和失败定位器表达预期。
3. 生成文件统一使用 LF，避免 Windows 与 Linux 产生无意义 diff。
4. 本目录不要放进 `samples/`，`samples/` 只放夹具本体。
