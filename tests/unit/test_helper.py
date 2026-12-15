"""Module contains tests for helpers.helper"""

import logging
import os

from helpers.helper import write_to_file

LOGGER = logging.getLogger("test_helper")


def test_write_to_file_safe_table_name(tmp_path):
    """Forbidden path characters in table name are replaced with underscore"""
    result = (["a"], [(1, 2)])
    result_dir = f"{tmp_path}{os.sep}"
    written = write_to_file(result, "db:user:table", result_dir, LOGGER)
    assert written is True
    assert (tmp_path / "db_user_table.html").exists()


def test_write_to_file_empty_result(tmp_path):
    """Empty result is not written to file"""
    result_dir = f"{tmp_path}{os.sep}"
    written = write_to_file(([], []), "first", result_dir, LOGGER)
    assert written is False
    assert not (tmp_path / "first.html").exists()


def test_write_to_file_escapes_html(tmp_path):
    """Values from database must be HTML-escaped in the report"""
    result_dir = f"{tmp_path}{os.sep}"
    result = (["a"], [("<b>&", None)])
    written = write_to_file(result, "first", result_dir, LOGGER)
    assert written is True
    content = (tmp_path / "first.html").read_text(encoding="utf-8")
    assert "&lt;b&gt;&amp;" in content
    assert "<b>&" not in content
    assert "<th>a</th>" in content
    assert "<td></td>" in content
