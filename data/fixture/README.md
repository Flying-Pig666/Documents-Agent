# Fixture 数据集目录

> 维护：数据与联调组

本目录存放固定输入样例、转换样例、评测集、预期输出、SHA-256 清单和离线校验工具，用于自动化测试、Agent 效果评测和接口联调。

## 目录结构

```text
data/fixture/
├── README.md
├── hash-manifest.csv
├── verify.ps1
├── samples/
│   ├── txt-minimal-v01.txt
│   ├── csv-minimal-v01.csv
│   ├── docx-minimal-v01.docx
│   ├── xlsx-minimal-v01.xlsx
│   ├── pptx-minimal-v01.pptx
│   ├── pdf-minimal-v01.pdf
│   └── png-minimal-v01.png
├── expected/
│   ├── *.expected.json
│   ├── expected-manifest.csv
│   ├── _extract.ps1
│   ├── build-expected.ps1
│   ├── verify-expected.ps1
│   └── README-expected.md
├── cases/
├── transform/
└── docs/
    └── minimal-fixtures.md
```

## 职责说明

1. `samples/`：只读的固定格式样例，供离线解析、预览和工具测试使用。v01 已按业务方真实文档替换内容，文件名沿用原命名规则。
2. `hash-manifest.csv`：记录文件路径、SHA-256、大小、来源、规模和预期用途。
3. `verify.ps1`：手工快速校验夹具字节。
4. `expected/`：每个夹具的预期解析结果基准，`verify-expected.ps1` 比对当前夹具与基准，`build-expected.ps1` 在夹具变更后重生成。
5. `backend/tests/test_fixture_manifest.py`：CI 中执行的离线完整性测试（清单、哈希、OOXML 结构、PDF/PNG 特征以及与 `expected/` 基准的一致性）。
6. `cases/`、`transform/`：后续评测集、转换样例目录。

## 校验命令

```powershell
# 夹具字节校验
powershell -NoProfile -File .\data\fixture\verify.ps1

# 预期结果校验
powershell -NoProfile -File .\data\fixture\expected\verify-expected.ps1

# CI 同款测试
uv run pytest backend/tests/test_fixture_manifest.py
```

## 协作规则

- 已发布样例不得原地修改；需要变更时新增版本并保留旧文件。
- 修改样例后必须同步更新 `hash-manifest.csv`，并重跑 `build-expected.ps1` 更新 `expected/` 基准。
- 提交前运行 `uv run pytest backend/tests/test_fixture_manifest.py`。
- 需要手工排查时运行 `powershell -File .\data\fixture\verify.ps1`。
- 夹具不得依赖网络、绝对路径或外部资源；OOXML 内不得存在 `TargetMode="External"` 的外链关系。
