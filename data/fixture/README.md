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
├── cases/
├── transform/
├── expected/
└── docs/
    └── minimal-fixtures.md
```

## 职责说明

1. `samples/`：只读的最小格式样例，供离线解析、预览和工具测试使用。
2. `hash-manifest.csv`：记录文件路径、SHA-256、大小、来源、规模和预期用途。
3. `verify.ps1`：手工快速校验夹具字节。
4. `backend/tests/test_fixture_manifest.py`：CI 中执行的离线完整性测试。
5. `cases/`、`transform/`、`expected/`：后续评测集、转换样例和预期结果目录。

## 协作规则

- 已发布样例不得原地修改；需要变更时新增版本并保留旧文件。
- 修改样例后必须同步更新 `hash-manifest.csv`。
- 提交前运行 `uv run pytest backend/tests/test_fixture_manifest.py`。
- 需要手工排查时运行 `powershell -File .\data\fixture\verify.ps1`。
- 夹具不得依赖网络、绝对路径或外部资源。
