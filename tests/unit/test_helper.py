"""Module contains tests for helpers.helper"""

import logging
import os

import pandas as pd

from helpers.helper import write_to_file

LOGGER = logging.getLogger("test_helper")


def test_write_to_file_safe_table_name(tmp_path):
    """Forbidden path characters in table name are replaced with underscore"""
    result = pd.DataFrame({"a": [1, 2]})
    result_dir = f"{tmp_path}{os.sep}"
    written = write_to_file(result, "db:user:table", result_dir, LOGGER)
    assert written is True
    assert (tmp_path / "db_user_table.html").exists()


def test_write_to_file_empty_result(tmp_path):
    """Empty result is not written to file"""
    result_dir = f"{tmp_path}{os.sep}"
    written = write_to_file(pd.DataFrame(), "first", result_dir, LOGGER)
    assert written is False
    assert not (tmp_path / "first.html").exists()
