"""Module contains tests for helpers.helper"""

import logging
import os

from helpers.helper import safe_file_stem, write_inventory_report, write_to_file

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
