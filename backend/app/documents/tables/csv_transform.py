from __future__ import annotations

import csv
import io
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from app.documents.tables.csv_adapter import CsvDocument, parse_csv_document
from app.documents.text.document import parse_text_document

ComparisonOperator = Literal["eq", "ne", "contains", "gt", "gte", "lt", "lte"]
Aggregation = Literal["count", "sum", "mean", "min", "max"]

_FORMULA_PREFIXES = ("=", "+", "-", "@")


@dataclass(frozen=True, slots=True)
class CsvFilter:
    column: str
    operator: ComparisonOperator
    value: str


@dataclass(frozen=True, slots=True)
class CsvSort:
    column: str
    descending: bool = False
    numeric: bool = False


@dataclass(frozen=True, slots=True)
class CsvGroupSummary:
    group_by: str
    value_column: str | None = None
    operation: Aggregation = "count"


@dataclass(frozen=True, slots=True)
class CsvTransformRules:
    trim_whitespace: bool = True
    fill_missing: tuple[tuple[str, str], ...] = ()
    drop_missing_columns: tuple[str, ...] = ()
    deduplicate_columns: tuple[str, ...] | None = None
    filters: tuple[CsvFilter, ...] = ()
    sort: CsvSort | None = None
    group_summary: CsvGroupSummary | None = None


@dataclass(frozen=True, slots=True)
class CsvTransformStats:
    input_rows: int
    output_rows: int
    trimmed_cells: int = 0
    filled_cells: int = 0
    dropped_missing_rows: int = 0
    duplicates_removed: int = 0
    filtered_out: int = 0
    warnings: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class CsvGroupResult:
    group_value: str
    value: float
    count: int


@dataclass(frozen=True, slots=True)
class CsvTransformResult:
    column_names: tuple[str, ...]
    rows: tuple[tuple[str, ...], ...]
    source_document: CsvDocument
    stats: CsvTransformStats
    group_summary: tuple[CsvGroupResult, ...] = ()


@dataclass(frozen=True, slots=True)
class CsvSerialization:
    text: str
    document: CsvDocument
    formula_escaped_count: int
    warnings: tuple[str, ...] = ()


def transform_csv_document(
    document: CsvDocument,
    rules: CsvTransformRules,
) -> CsvTransformResult:
    column_index = _column_index(document.column_names)
    rows = [list(record.values) for record in document.records]
    input_rows = len(rows)
    trimmed_cells = 0
    filled_cells = 0

    if rules.trim_whitespace:
        for row in rows:
            for index, value in enumerate(row):
                stripped = value.strip()
                if stripped != value:
                    row[index] = stripped
                    trimmed_cells += 1

    for column, replacement in rules.fill_missing:
        index = _resolve_column(column_index, column)
        for row in rows:
            if _is_missing(row[index]):
                row[index] = replacement
                filled_cells += 1

    dropped_missing_rows = 0
    if rules.drop_missing_columns:
        missing_indexes = tuple(
            _resolve_column(column_index, column)
            for column in rules.drop_missing_columns
        )
        retained: list[list[str]] = []
        for row in rows:
            if any(_is_missing(row[index]) for index in missing_indexes):
                dropped_missing_rows += 1
            else:
                retained.append(row)
        rows = retained

    duplicates_removed = 0
    deduplicate_indexes: tuple[int, ...] | None = None
    if rules.deduplicate_columns is not None:
        deduplicate_indexes = tuple(
            _resolve_column(column_index, column)
            for column in rules.deduplicate_columns
        )
        seen: set[tuple[str, ...]] = set()
        retained = []
        for row in rows:
            key = tuple(row[index] for index in deduplicate_indexes)
            if key in seen:
                duplicates_removed += 1
                continue
            seen.add(key)
            retained.append(row)
        rows = retained

    warnings: list[str] = []
    filtered_out = 0
    if rules.filters:
        retained = []
        for row in rows:
            if all(_matches_filter(row, column_index, item, warnings) for item in rules.filters):
                retained.append(row)
            else:
                filtered_out += 1
        rows = retained

    group_summary = (
        _summarize(rows, column_index, rules.group_summary)
        if rules.group_summary is not None
        else ()
    )

    if rules.sort is not None:
        rows = _sort_rows(rows, column_index, rules.sort)

    return CsvTransformResult(
        column_names=document.column_names,
        rows=tuple(tuple(row) for row in rows),
        source_document=document,
        stats=CsvTransformStats(
            input_rows=input_rows,
            output_rows=len(rows),
            trimmed_cells=trimmed_cells,
            filled_cells=filled_cells,
            dropped_missing_rows=dropped_missing_rows,
            duplicates_removed=duplicates_removed,
            filtered_out=filtered_out,
            warnings=tuple(dict.fromkeys(warnings)),
        ),
        group_summary=group_summary,
    )


def serialize_csv_document(
    document: CsvDocument,
    *,
    escape_formulas: bool = True,
) -> CsvSerialization:
    row_values = [list(document.column_names)]
    row_values.extend(list(record.values) for record in document.records)
    return _serialize_values(
        row_values,
        document,
        escape_formulas=escape_formulas,
    )


def serialize_csv_result(
    result: CsvTransformResult,
    *,
    escape_formulas: bool = True,
) -> CsvSerialization:
    row_values = [list(result.column_names)]
    row_values.extend(list(row) for row in result.rows)
    return _serialize_values(
        row_values,
        result.source_document,
        escape_formulas=escape_formulas,
    )


def write_csv_document(
    document: CsvDocument,
    destination: Path,
    *,
    escape_formulas: bool = True,
) -> CsvSerialization:
    serialized = serialize_csv_document(
        document,
        escape_formulas=escape_formulas,
    )
    with destination.open("xb") as output:
        output.write(serialized.text.encode("utf-8"))
    reopened = parse_csv_document(destination.read_bytes())
    if len(reopened.records) != len(serialized.document.records):
        raise ValueError("CSV 输出重新解析后的记录数量不一致")
    return CsvSerialization(
        text=serialized.text,
        document=reopened,
        formula_escaped_count=serialized.formula_escaped_count,
        warnings=serialized.warnings,
    )


def _serialize_values(
    rows: list[list[str]],
    document: CsvDocument,
    *,
    escape_formulas: bool,
) -> CsvSerialization:
    formula_escaped_count = 0
    safe_rows: list[list[str]] = []
    for row in rows:
        safe_row: list[str] = []
        for value in row:
            if escape_formulas and value.startswith(_FORMULA_PREFIXES):
                safe_row.append("'" + value)
                formula_escaped_count += 1
            else:
                safe_row.append(value)
        safe_rows.append(safe_row)

    newline_style = parse_text_document(document.decoded.text).newline_style
    line_terminator = {
        "crlf": "\r\n",
        "cr": "\r",
    }.get(newline_style, "\n")
    stream = io.StringIO(newline="")
    writer = csv.writer(
        stream,
        delimiter=document.dialect.delimiter,
        quotechar=document.dialect.quotechar,
        lineterminator=line_terminator,
    )
    writer.writerows(safe_rows)
    text = stream.getvalue()
    warnings = (
        ("CSV_FORMULA_INJECTION_ESCAPED",) if formula_escaped_count else ()
    )
    return CsvSerialization(
        text=text,
        document=parse_csv_document(text),
        formula_escaped_count=formula_escaped_count,
        warnings=warnings,
    )


def _column_index(column_names: tuple[str, ...]) -> dict[str, int]:
    if len(set(column_names)) != len(column_names):
        raise ValueError("CSV 列名不能重复")
    return {name: index for index, name in enumerate(column_names)}


def _resolve_column(column_index: dict[str, int], column: str) -> int:
    try:
        return column_index[column]
    except KeyError as exc:
        raise ValueError(f"CSV 列不存在: {column}") from exc


def _is_missing(value: str) -> bool:
    return not value.strip()


def _matches_filter(
    row: list[str],
    column_index: dict[str, int],
    item: CsvFilter,
    warnings: list[str],
) -> bool:
    actual = row[_resolve_column(column_index, item.column)]
    if item.operator == "eq":
        return actual == item.value
    if item.operator == "ne":
        return actual != item.value
    if item.operator == "contains":
        return item.value in actual

    try:
        left = float(actual)
        right = float(item.value)
    except ValueError:
        warnings.append("CSV_FILTER_VALUE_INVALID")
        return False
    if item.operator == "gt":
        return left > right
    if item.operator == "gte":
        return left >= right
    if item.operator == "lt":
        return left < right
    return left <= right


def _sort_rows(
    rows: list[list[str]],
    column_index: dict[str, int],
    sort: CsvSort,
) -> list[list[str]]:
    index = _resolve_column(column_index, sort.column)
    if sort.numeric:
        def numeric_key(row: list[str]) -> tuple[bool, float]:
            try:
                return (False, float(row[index]))
            except ValueError:
                return (True, 0.0)

        return sorted(rows, key=numeric_key, reverse=sort.descending)
    return sorted(rows, key=lambda row: row[index], reverse=sort.descending)


def _summarize(
    rows: list[list[str]],
    column_index: dict[str, int],
    summary: CsvGroupSummary,
) -> tuple[CsvGroupResult, ...]:
    group_index = _resolve_column(column_index, summary.group_by)
    grouped: dict[str, list[float]] = {}
    for row in rows:
        group = row[group_index]
        grouped.setdefault(group, [])
        if summary.operation == "count":
            grouped[group].append(1.0)
        else:
            if summary.value_column is None:
                raise ValueError("非 count 汇总必须指定 value_column")
            value_index = _resolve_column(column_index, summary.value_column)
            try:
                grouped[group].append(float(row[value_index]))
            except ValueError as exc:
                raise ValueError("汇总列包含非数值内容") from exc

    results: list[CsvGroupResult] = []
    for group in sorted(grouped):
        values = grouped[group]
        if summary.operation == "count":
            value = float(len(values))
        elif summary.operation == "sum":
            value = sum(values)
        elif summary.operation == "mean":
            value = sum(values) / len(values)
        elif summary.operation == "min":
            value = min(values)
        else:
            value = max(values)
        results.append(
            CsvGroupResult(
                group_value=group,
                value=value,
                count=len(values),
            ),
        )
    return tuple(results)
