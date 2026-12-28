"""Module contains tests for helpers.helper"""

import csv

import logging
import os
from pathlib import Path

import pytest
from jinja2 import Environment

from helpers.helper import (
    REPORT_TEMPLATE,
    load_report_template,
    max_parallel_workers,
    safe_file_stem,
    write_index_report,
    write_inventory_report,
    write_schema_report,
    write_table_csv,
    write_to_file,
    write_views_report,
)
from helpers.schema_objects import SchemaDiffResult

LOGGER = logging.getLogger("test_helper")


def test_write_to_file_safe_table_name(tmp_path):
    """Forbidden path characters in table name are replaced with underscore"""
    result = (["a"], [(1, 2)])
    result_dir = f"{tmp_path}{os.sep}"
    written = write_to_file(result, "db:user:table", result_dir, LOGGER)
    assert written == f"{result_dir}db_user_table.html"
    assert (tmp_path / "db_user_table.html").exists()


def test_write_to_file_empty_result(tmp_path):
    """Empty result is not written to file, None is returned"""
    result_dir = f"{tmp_path}{os.sep}"
    written = write_to_file(([], []), "first", result_dir, LOGGER)
    assert written is None
    assert not (tmp_path / "first.html").exists()


def test_write_to_file_escapes_html(tmp_path):
    """Values from database must be HTML-escaped in the report"""
    result_dir = f"{tmp_path}{os.sep}"
    result = (["a"], [("<b>&", None)])
    written = write_to_file(result, "first", result_dir, LOGGER)
    assert written == f"{result_dir}first.html"
    content = (tmp_path / "first.html").read_text(encoding="utf-8")
    assert "&lt;b&gt;&amp;" in content
    assert "<b>&" not in content
    assert "<th>a</th>" in content
    assert "<td>NULL</td>" in content


def test_safe_file_stem_reserved_windows_names():
    """Windows reserved device names must be prefixed to stay creatable"""
    assert safe_file_stem("con") == "_con"
    assert safe_file_stem("NUL.txt") == "_NUL.txt"
    assert safe_file_stem("com1") == "_com1"
    assert safe_file_stem("regular") == "regular"


def test_write_table_csv(tmp_path):
    """CSV export is utf-8-sig (Excel-ready), NULL literal for None (#104)"""
    result_dir = f"{tmp_path}{os.sep}"
    result = (["a", "b"], [(1, None), ("x, y", 2)])
    written, truncated = write_table_csv(result, "first", result_dir, LOGGER)
    assert written == f"{result_dir}first.csv"
    assert truncated is False
    raw = (tmp_path / "first.csv").read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf")
    with open(tmp_path / "first.csv", "r", encoding="utf-8-sig", newline="") as file:
        parsed = list(csv.reader(file))
    assert parsed == [["a", "b"], ["1", "NULL"], ["x, y", "2"]]


def test_write_table_csv_escapes_formulas(tmp_path):
    """Cells starting with '=' get an apostrophe prefix (CWE-1236);
    negative numbers and '+' strings stay untouched (#104)"""
    result_dir = f"{tmp_path}{os.sep}"
    result = (
        ["a", "b", "c"],
        [("=SUM(A1:B1)", '=HYPERLINK("http://x")', -123.45), ("+79123456789", "=cmd|'x'!A1", None)],
    )
    written, truncated = write_table_csv(result, "tricky", result_dir, LOGGER)
    assert written == f"{result_dir}tricky.csv"
    assert truncated is False
    with open(tmp_path / "tricky.csv", "r", encoding="utf-8-sig", newline="") as file:
        parsed = list(csv.reader(file))
    assert parsed == [
        ["a", "b", "c"],
        ["'=SUM(A1:B1)", '\'=HYPERLINK("http://x")', "-123.45"],
        ["+79123456789", "'=cmd|'x'!A1", "NULL"],
    ]


def test_write_table_csv_no_rows(tmp_path):
    """No differing rows means no CSV file and None returned"""
    result_dir = f"{tmp_path}{os.sep}"
    written, truncated = write_table_csv(([], []), "first", result_dir, LOGGER)
    assert written is None
    assert truncated is False
    assert not (tmp_path / "first.csv").exists()


def test_write_table_csv_truncates(tmp_path):
    """A positive max_rows caps the data rows and appends a marker row (#132)"""
    result_dir = f"{tmp_path}{os.sep}"
    result = (["a"], [(1,), (2,), (3,), (4,), (5,)])
    written, truncated = write_table_csv(result, "big", result_dir, LOGGER, max_rows=2)
    assert written == f"{result_dir}big.csv"
    assert truncated is True
    with open(tmp_path / "big.csv", "r", encoding="utf-8-sig", newline="") as file:
        parsed = list(csv.reader(file))
    assert parsed == [["a"], ["1"], ["2"], ["Truncated: showing first 2 of 5 differing rows"]]


def test_write_table_csv_limit_not_reached(tmp_path):
    """Diff rows within the limit are written fully without a marker (#132)"""
    result_dir = f"{tmp_path}{os.sep}"
    result = (["a"], [(1,), (2,)])
    written, truncated = write_table_csv(result, "small", result_dir, LOGGER, max_rows=2)
    assert written == f"{result_dir}small.csv"
    assert truncated is False
    with open(tmp_path / "small.csv", "r", encoding="utf-8-sig", newline="") as file:
        parsed = list(csv.reader(file))
    assert parsed == [["a"], ["1"], ["2"]]


def test_write_table_csv_zero_limit_is_unlimited(tmp_path):
    """max_rows of 0 (or negative/None) keeps the unlimited behavior (#132)"""
    result_dir = f"{tmp_path}{os.sep}"
    result = (["a"], [(1,), (2,), (3,)])
    for limit in (0, -1, None):
        written, truncated = write_table_csv(result, "t", result_dir, LOGGER, max_rows=limit)
        assert written == f"{result_dir}t.csv"
        assert truncated is False
        with open(tmp_path / "t.csv", "r", encoding="utf-8-sig", newline="") as file:
            parsed = list(csv.reader(file))
        assert parsed == [["a"], ["1"], ["2"], ["3"]]


def test_write_inventory_report_sections(tmp_path):
    """Inventory report renders missing tables and skipped reasons, escaped (#101)"""
    result_dir = f"{tmp_path}{os.sep}"
    inventory: dict = {
        "missing_in_prod": ["ghost<table>"],
        "missing_in_test": [],
        "skipped_with_reason": {"drifted": "Uniq columns for table drifted on host:base - b"},
        "structure_drift": {},
    }
    written = write_inventory_report(inventory, result_dir, LOGGER)
    assert written == f"{result_dir}inventory.html"
    content = (tmp_path / "inventory.html").read_text(encoding="utf-8")
    assert "ghost&lt;table&gt;" in content
    assert "<b>ghost" not in content
    assert "Missing in prod" in content
    assert "Missing in test" not in content
    assert "<td>drifted</td>" in content
    assert "Uniq columns" in content
    assert "Included with different structure" not in content


def test_write_inventory_report_structure_drift(tmp_path):
    """Structure drift of explicitly included tables is rendered (#101)"""
    result_dir = f"{tmp_path}{os.sep}"
    inventory: dict = {
        "missing_in_prod": [],
        "missing_in_test": [],
        "skipped_with_reason": {},
        "structure_drift": {"inc": "Uniq columns for table inc on host:base - b"},
    }
    write_inventory_report(inventory, result_dir, LOGGER)
    content = (tmp_path / "inventory.html").read_text(encoding="utf-8")
    assert "Included with different structure" in content
    assert "<td>inc</td>" in content
    assert "Uniq columns" in content


def test_write_inventory_report_clean(tmp_path):
    """Clean inventory renders the all-present note instead of empty sections"""
    result_dir = f"{tmp_path}{os.sep}"
    inventory: dict = {
        "missing_in_prod": [],
        "missing_in_test": [],
        "skipped_with_reason": {},
        "structure_drift": {},
    }
    write_inventory_report(inventory, result_dir, LOGGER)
    content = (tmp_path / "inventory.html").read_text(encoding="utf-8")
    assert "matching structures" in content
    assert "Missing in prod" not in content
    assert "Skipped from comparing" not in content


def make_index(inventory, rows, errors=None, check_schema=True):
    """Builds full index data for write_index_report tests"""
    return {
        "generated": "2026-01-01 00:00:00 UTC",
        "check_schema": check_schema,
        "comparing_time": "0:00:01",
        "totals": {"tables": len(rows), "with_diffs": 0, "errors": len(errors or {})},
        "rows": rows,
        "errors": errors or {},
        "inventory": inventory,
    }


def test_write_index_report_escapes_table_names(tmp_path):
    """Index page must escape table names coming from the database (#102)"""
    index: dict = make_index(
        {
            "missing_in_prod": [],
            "missing_in_test": [],
            "skipped_with_reason": {},
            "structure_drift": {},
        },
        [
            {
                "table": "ghost<table>",
                "status": "Identical",
                "schema_diff_rows": 0,
                "data_diff_rows": 0,
                "schema_link": None,
                "data_link": None,
            }
        ],
    )
    written = write_index_report(index, f"{tmp_path}{os.sep}", LOGGER)
    assert written == f"{tmp_path}{os.sep}index.html"
    content = (tmp_path / "index.html").read_text(encoding="utf-8")
    assert "ghost&lt;table&gt;" in content
    assert "<td>ghost<table>" not in content
    assert "&mdash;" in content


def test_write_index_report_composition_and_errors(tmp_path):
    """Index renders composition mismatches, error block and links (#102)"""
    index: dict = make_index(
        {
            "missing_in_prod": ["ghost"],
            "missing_in_test": [],
            "skipped_with_reason": {"drifted": "Uniq columns"},
            "structure_drift": {},
        },
        [
            {
                "table": "first",
                "status": "Failed",
                "schema_diff_rows": 0,
                "data_diff_rows": 0,
                "schema_link": None,
                "data_link": None,
            }
        ],
        errors={"first": "RuntimeError: attach failed"},
    )
    write_index_report(index, f"{tmp_path}{os.sep}", LOGGER)
    content = (tmp_path / "index.html").read_text(encoding="utf-8")
    assert "Missing in prod" in content
    assert "ghost" in content
    assert "drifted (Uniq columns)" in content
    assert "RuntimeError: attach failed" in content
    assert '<a href="inventory.html">inventory.html</a>' in content
    assert '<a href="metadata/first.html">schema</a>' not in content


def test_write_index_report_schema_not_checked(tmp_path):
    """Schema-disabled runs render n/a cells, data-only statuses and links (#102)"""
    index: dict = make_index(
        {
            "missing_in_prod": [],
            "missing_in_test": [],
            "skipped_with_reason": {},
            "structure_drift": {},
        },
        [
            {
                "table": "first",
                "status": "Data identical (schema not checked)",
                "schema_diff_rows": None,
                "data_diff_rows": 0,
                "schema_link": None,
                "data_link": None,
            },
            {
                "table": "second",
                "status": "Data differs",
                "schema_diff_rows": None,
                "data_diff_rows": 2,
                "schema_link": None,
                "data_link": "data/second.html",
            },
        ],
        check_schema=False,
    )
    write_index_report(index, f"{tmp_path}{os.sep}", LOGGER)
    content = (tmp_path / "index.html").read_text(encoding="utf-8")
    assert "<td>n/a</td>" in content
    assert "Data identical (schema not checked)" in content
    assert "Schema checking</th><td>disabled</td>" in content
    assert '<a href="data/second.html">data</a>' in content
    assert 'href="metadata/' not in content


def test_write_to_file_uses_custom_template(tmp_path):
    """A preloaded custom template replaces the built-in one (issue #111)"""
    template_path = tmp_path / "custom.tpl"
    template_path.write_text("<p>{{ table }}:{{ rows|length }}</p>", encoding="utf-8")
    template = load_report_template(str(template_path), LOGGER)
    result_file = write_to_file((["id"], [(1,)]), "t", f"{tmp_path}{os.sep}", LOGGER, template)
    assert result_file is not None
    content = Path(result_file).read_text(encoding="utf-8")
    assert content == "<p>t:1</p>"


def test_load_report_template_builtin_fallback():
    """Empty and None paths return the built-in template"""
    assert load_report_template(None, LOGGER) is REPORT_TEMPLATE
    assert load_report_template("", LOGGER) is REPORT_TEMPLATE


def test_load_report_template_missing_file(tmp_path):
    """A missing template file raises a clear ValueError"""
    with pytest.raises(ValueError, match="could not be read"):
        load_report_template(str(tmp_path / "missing.tpl"), LOGGER)


def test_load_report_template_invalid_syntax(tmp_path):
    """A template with broken jinja2 syntax raises a clear ValueError"""
    bad = tmp_path / "bad.tpl"
    bad.write_text("{% if %}", encoding="utf-8")
    with pytest.raises(ValueError, match="syntax"):
        load_report_template(str(bad), LOGGER)


def test_load_report_template_undefined_variable(tmp_path):
    """A typo in a template variable name raises a clear ValueError (#111 review)"""
    typo = tmp_path / "typo.tpl"
    typo.write_text("<p>{{ tablee }}</p>", encoding="utf-8")
    with pytest.raises(ValueError, match="undefined variable"):
        load_report_template(str(typo), LOGGER)


def test_load_report_template_not_utf8(tmp_path):
    """A non-UTF-8 template file raises a clear ValueError"""
    binary = tmp_path / "binary.tpl"
    binary.write_bytes(b"\xff\xfe\x00binary")
    with pytest.raises(ValueError, match="UTF-8"):
        load_report_template(str(binary), LOGGER)


def test_write_schema_report_renders_sections(tmp_path):
    """Extra kinds render as titled sections after the columns table (#129)"""
    result = SchemaDiffResult(
        {
            "columns": (["A"], [("x",), ("y",)]),
            "indexes": (["INDEX_NAME", "UNIQUE", "COLUMN_NAME", "SEQ_NO"], [("idx", "NO", "a", 1)]),
            "constraints": (["CONSTRAINT_NAME"], []),
            "triggers": (["TRIGGER_NAME", "EVENT", "TIMING", "STATEMENT"], [("trg", "INSERT")]),
        }
    )
    result_dir = f"{tmp_path}{os.sep}"
    written = write_schema_report(result, "first", result_dir, LOGGER)
    assert written == f"{result_dir}first.html"
    html = (tmp_path / "first.html").read_text(encoding="utf-8")
    assert "<h2>Indexes</h2>" in html
    assert "<h2>Triggers</h2>" in html
    assert "Constraints" not in html  # empty section is omitted
    assert "idx" in html and "trg" in html


def test_write_schema_report_empty_result(tmp_path):
    """A schema result without any diff writes no file"""
    result = SchemaDiffResult({"columns": (["A"], []), "indexes": (["INDEX_NAME"], [])})
    result_dir = f"{tmp_path}{os.sep}"
    assert write_schema_report(result, "first", result_dir, LOGGER) is None
    assert not (tmp_path / "first.html").exists()


def test_write_schema_report_custom_template_without_sections(tmp_path):
    """Custom templates that ignore sections keep working"""
    template = Environment(autoescape=True).from_string("table={{ table }} n={{ rows | length }}")
    result = SchemaDiffResult(
        {"columns": (["A"], [("x",)]), "indexes": (["INDEX_NAME"], [("idx", "NO", "a", 1)])}
    )
    result_dir = f"{tmp_path}{os.sep}"
    written = write_schema_report(result, "first", result_dir, LOGGER, template)
    assert (tmp_path / "first.html").read_text(encoding="utf-8") == "table=first n=1"
    assert written == f"{result_dir}first.html"


def test_write_views_report(tmp_path):
    """View diffs are written to views.html; empty diff writes nothing"""
    result_dir = f"{tmp_path}{os.sep}"
    assert write_views_report([], result_dir, LOGGER) is None
    written = write_views_report([("v1", "select 1")], result_dir, LOGGER)
    assert written == f"{result_dir}views.html"
    html = (tmp_path / "views.html").read_text(encoding="utf-8")
    assert "Views differing" in html
    assert "select 1" in html


def test_max_parallel_workers_counts_cpus(monkeypatch):
    """Worker cap equals the CPU count, at least one (issue #130)"""
    monkeypatch.setattr(os, "cpu_count", lambda: 4)
    assert max_parallel_workers() == 4


def test_max_parallel_workers_falls_back_to_one(monkeypatch):
    """cpu_count() returning None still yields a usable cap of 1"""
    monkeypatch.setattr(os, "cpu_count", lambda: None)
    assert max_parallel_workers() == 1
