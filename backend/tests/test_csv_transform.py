from __future__ import annotations

from pathlib import Path

import pytest
from app.documents.tables.csv_adapter import parse_csv_document
from app.documents.tables.csv_transform import (
    CsvFilter,
    CsvGroupSummary,
    CsvSort,
    CsvTransformRules,
    serialize_csv_document,
    serialize_csv_result,
    transform_csv_document,
    write_csv_document,
)


def test_transform_csv_cleans_fills_and_removes_duplicates() -> None:
    source = (
        "name,city,amount\n"
        " Alice ,北京,10\n"
        "Bob, 上海 ,20\n"
        "Alice,北京,10\n"
        "Cara,,30\n"
    )
    document = parse_csv_document(source)

    result = transform_csv_document(
        document,
        CsvTransformRules(
            fill_missing=(("city", "未知"),),
            deduplicate_columns=("name", "city", "amount"),
        ),
    )

    assert result.column_names == ("name", "city", "amount")
    assert result.rows == (
        ("Alice", "北京", "10"),
        ("Bob", "上海", "20"),
        ("Cara", "未知", "30"),
    )
    assert result.stats.trimmed_cells == 2
    assert result.stats.filled_cells == 1
    assert result.stats.duplicates_removed == 1
    assert document.records[0].values == (" Alice ", "北京", "10")


def test_transform_csv_filters_sorts_and_builds_reproducible_summary() -> None:
    document = parse_csv_document(
        "department,amount\n"
        "销售,10\n"
        "研发,50\n"
        "销售,30\n"
        "研发,20\n"
        "销售,5\n"
    )

    result = transform_csv_document(
        document,
        CsvTransformRules(
            filters=(CsvFilter("amount", "gt", "5"),),
            sort=CsvSort("amount", descending=True, numeric=True),
            group_summary=CsvGroupSummary(
                group_by="department",
                value_column="amount",
                operation="sum",
            ),
        ),
    )

    assert [row[1] for row in result.rows] == ["50", "30", "20", "10"]
    assert [
        (item.group_value, item.value, item.count)
        for item in result.group_summary
    ] == [
        ("研发", 70.0, 2),
        ("销售", 40.0, 2),
    ]
    assert result.stats.filtered_out == 1


def test_group_summary_count_reports_rows_per_group() -> None:
    document = parse_csv_document(
        "department,amount\n销售,10\n研发,50\n销售,30\n"
    )

    result = transform_csv_document(
        document,
        CsvTransformRules(
            group_summary=CsvGroupSummary(
                group_by="department",
                operation="count",
            ),
        ),
    )

    assert [
        (item.group_value, item.value, item.count)
        for item in result.group_summary
    ] == [
        ("研发", 1.0, 1),
        ("销售", 2.0, 2),
    ]


def test_serialize_csv_escapes_formula_prefixes_without_mutating_source() -> None:
    document = parse_csv_document(
        "name,value\nAlice,=1+1\nBob,+cmd\nCara,-2\nDan,@SUM(A1:A2)\n"
    )

    serialized = serialize_csv_document(document)

    assert "'=1+1" in serialized.text
    assert "'+cmd" in serialized.text
    assert "'-2" in serialized.text
    assert "'@SUM(A1:A2)" in serialized.text
    assert serialized.formula_escaped_count == 4
    assert serialized.warnings == ("CSV_FORMULA_INJECTION_ESCAPED",)
    assert document.records[0].values == ("Alice", "=1+1")


def test_transform_csv_accepts_explicitly_preserved_formula_text() -> None:
    document = parse_csv_document("name,value\nAlice,=1+1\n")

    serialized = serialize_csv_document(document, escape_formulas=False)

    assert "=1+1" in serialized.text
    assert "'=1+1" not in serialized.text
    assert serialized.formula_escaped_count == 0


def test_write_csv_document_creates_new_reopenable_utf8_file(tmp_path: Path) -> None:
    document = parse_csv_document("name,value\nAlice,10\n")
    destination = tmp_path / "clean.csv"

    written = write_csv_document(document, destination)

    assert destination.read_bytes().startswith(b"name,value\n")
    assert written.document.records[0].values == ("Alice", "10")
    with pytest.raises(FileExistsError):
        write_csv_document(document, destination)


def test_serialize_transform_result_emits_new_cleaned_csv() -> None:
    document = parse_csv_document("name,city\n Alice ,北京\nBob,\n")
    result = transform_csv_document(
        document,
        CsvTransformRules(fill_missing=(("city", "未知"),)),
    )

    serialized = serialize_csv_result(result)

    assert serialized.document.records[0].values == ("Alice", "北京")
    assert serialized.document.records[1].values == ("Bob", "未知")
    assert document.records[0].values == (" Alice ", "北京")
