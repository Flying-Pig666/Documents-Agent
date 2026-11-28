# pyright: reportMissingTypeStubs=false, reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportAttributeAccessIssue=false, reportGeneralTypeIssues=false, reportOptionalMemberAccess=false, reportOperatorIssue=false
"""BE3 Excel 文档适配工具。

提取工作表/区域定位、图表信息、哈希校验，并增加行数限制。
"""

from __future__ import annotations

import hashlib
import shutil
from pathlib import Path
from typing import Any

import openpyxl
from openpyxl.utils import get_column_letter
from pydantic import BaseModel, Field

from backend.app.office.common import (
    CODE_FILE_NOT_FOUND,
    CODE_INVALID_ARGUMENT,
    CODE_PROCESSING_ERROR,
    CODE_UNSUPPORTED_FORMAT,
    ToolMeta,
    fail,
    make_result,
)

MAX_ROWS_LIMIT = 100_000


def _calculate_sha256(file_path: Path) -> str:
    """计算文件的 SHA-256 哈希值。"""
    sha256_hash = hashlib.sha256()
    with open(file_path, "rb") as f:
        for byte_block in iter(lambda: f.read(4096), b""):
            sha256_hash.update(byte_block)
    return sha256_hash.hexdigest()


class ExcelReadSummaryParams(BaseModel):
    """Excel 工作簿摘要读取参数。"""
    xlsx_path: str = Field(..., description="staging 中 .xlsx 文件的路径字符串")


class ExcelWriteCellParams(BaseModel):
    """向 Excel 新副本写入单元格的参数。"""
    xlsx_path: str = Field(..., description="源 .xlsx 路径字符串（只读）")
    output_path: str = Field(..., description="新 .xlsx 输出路径，不能与源文件相同")
    sheet_name: str = Field(..., min_length=1, description="工作表名称")
    cell: str = Field(..., description="单元格坐标，如 A1、B3")
    value: Any = Field(..., description="要写入的值")


EXCEL_READ_SUMMARY_META = ToolMeta(
    name="excel_read_summary",
    description="读取 Excel 工作簿的 sheet 名称、维度、图表信息和文件哈希，限制最大行数。",
    parameters_schema=ExcelReadSummaryParams.model_json_schema(),
)

EXCEL_WRITE_CELL_META = ToolMeta(
    name="excel_write_cell",
    description="复制源 .xlsx 到新路径，并在新副本的指定单元格写入值；源文件不变。",
    parameters_schema=ExcelWriteCellParams.model_json_schema(),
)


def excel_read_summary(xlsx_path: str) -> dict[str, Any]:
    """只读读取工作簿摘要、区域维度和图表。"""
    path = Path(xlsx_path)
    if not path.exists():
        return fail(CODE_FILE_NOT_FOUND, f"Excel 文件不存在: {xlsx_path}")
    if path.suffix.lower() != ".xlsx":
        return fail(CODE_UNSUPPORTED_FORMAT, f"不是 .xlsx 文件: {xlsx_path}")

    wb: openpyxl.Workbook | None = None
    try:
        hash_before = _calculate_sha256(path)
        
        # 使用 data_only=True 读取公式缓存值
        wb = openpyxl.load_workbook(str(path), read_only=True, data_only=True)
        
        sheets_info: list[dict[str, Any]] = []
        total_rows = 0

        for ws in wb.worksheets:
            # 兼容 read_only 模式下 max_row 或 max_column 返回 None 的坑
            max_r = ws.max_row or 0
            max_c = ws.max_column or 0
            
            total_rows += max_r
            if total_rows > MAX_ROWS_LIMIT:
                return fail(CODE_INVALID_ARGUMENT, f"总行数超过限制 {MAX_ROWS_LIMIT}")

            # 手动拼接 dimensions，避免直接读取 ws.dimensions 报错
            if max_r > 0 and max_c > 0:
                dims = f"A1:{get_column_letter(max_c)}{max_r}"
            else:
                dims = "A1:A1"
            
            # 提取图表信息
            chart_count = len(getattr(ws, "_charts", []))
            
            sheets_info.append({
                "name": ws.title,
                "dimensions": dims,
                "max_row": max_r,
                "max_column": max_c,
                "chart_count": chart_count,
            })

        # 提前关闭文件释放句柄
        wb.close()
        wb = None 
        
        hash_after = _calculate_sha256(path)

        if hash_before != hash_after:
            return fail(CODE_PROCESSING_ERROR, "原 Excel 文件哈希发生变化！")

        return make_result(
            data={
                "file_hash": hash_before,
                "total_sheets": len(sheets_info),
                "sheets": sheets_info,
            }
        )
    except Exception as exc:  # noqa: BLE001
        return fail(CODE_PROCESSING_ERROR, f"Excel 读取失败: {exc}")
    finally:
        if wb is not None:
            wb.close()


def excel_write_cell(
    xlsx_path: str,
    output_path: str,
    sheet_name: str,
    cell: str,
    value: Any,
) -> dict[str, Any]:
    """复制源文件后在新副本写入单元格，并校验源文件不变。"""
    src = Path(xlsx_path)
    dst = Path(output_path)

    if not src.exists():
        return fail(CODE_FILE_NOT_FOUND, f"源 Excel 不存在: {xlsx_path}")
    if src.suffix.lower() != ".xlsx":
        return fail(CODE_UNSUPPORTED_FORMAT, f"源不是 .xlsx: {xlsx_path}")
    if dst.suffix.lower() != ".xlsx":
        return fail(CODE_INVALID_ARGUMENT, "输出路径必须为 .xlsx")
    if src.resolve() == dst.resolve():
        return fail(CODE_INVALID_ARGUMENT, "输出路径不能与源文件相同")

    wb: openpyxl.Workbook | None = None
    try:
        hash_before = _calculate_sha256(src)
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dst)

        wb = openpyxl.load_workbook(str(dst))
        if sheet_name not in wb.sheetnames:
            wb.close()
            wb = None
            return fail(
                CODE_INVALID_ARGUMENT,
                f"sheet 不存在: {sheet_name}；可用: {wb.sheetnames if wb else []}",
            )

        ws = wb[sheet_name]
        ws[cell] = value
        wb.save(str(dst))
        
        wb.close()
        wb = None
        
        hash_after = _calculate_sha256(src)

        if hash_before != hash_after:
            return fail(CODE_PROCESSING_ERROR, "原 Excel 文件在处理中被修改！")

        return make_result(
            data={
                "output_path": str(dst),
                "sheet_name": sheet_name,
                "cell": cell,
                "size_bytes": dst.stat().st_size,
            }
        )
    except Exception as exc:  # noqa: BLE001
        return fail(CODE_PROCESSING_ERROR, f"Excel 写入失败: {exc}")
    finally:
        if wb is not None:
            wb.close()