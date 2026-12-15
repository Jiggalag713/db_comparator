"""Module contains tests for start_comparing"""
import json
import logging
import os
from datetime import timedelta
from types import SimpleNamespace

import pandas as pd

from logic.start_comparing import check_table_data, check_table_metadata, \
    check_tables_data, check_tables_metadata, completed_percent, start, write_summary

LOGGER = logging.getLogger('test_start_comparing')


class FakeProgressWindow:
    """Captures thread-safe progress window calls"""

    def __init__(self):
        self.calls = []

    def set_comparing_title(self, title):
        """Records title call"""
        self.calls.append(('title', title))

    def set_schema_progress(self, completed):
        """Records schema progress call"""
        self.calls.append(('schema_progress', completed))

    def set_schema_label(self, message):
        """Records schema label call"""
        self.calls.append(('schema_label', message))

    def set_data_progress(self, completed):
        """Records data progress call"""
        self.calls.append(('data_progress', completed))

    def set_data_label(self, message):
        """Records data label call"""
        self.calls.append(('data_label', message))

    def set_result_label(self, _message, link):
        """Records result label call"""
        self.calls.append(('result_label', link))

def make_variables(result_dir, result):
    """Builds variables mock with predefined comparison result"""
    return SimpleNamespace(
        default_values=SimpleNamespace(
            selected_schema_columns=['column_name'],
            checks_customization={'check_schema': True}),
        sql_variables=SimpleNamespace(
            logger=LOGGER,
            tables=SimpleNamespace(get_compare=lambda: ['first']),
            columns=SimpleNamespace(excluded=[]),
            compare_table_metadata=lambda table, columns: result,
            compare_data=lambda table, excluded_columns=None: result),
        system_config=SimpleNamespace(
            directories=SimpleNamespace(metadata_dir=f'{result_dir}{os.sep}',
                                        data_dir=f'{result_dir}{os.sep}')))


def test_check_tables_metadata_empty():
    """check_tables_metadata returns zero timedelta and no counts for empty list"""
    variables = SimpleNamespace(sql_variables=SimpleNamespace(logger=LOGGER))
    elapsed, counts = check_tables_metadata(variables, [], None)
    assert elapsed == timedelta(0)
    assert not counts


def test_check_tables_data_empty():
    """check_tables_data returns zero timedelta and no counts for empty list"""
    variables = SimpleNamespace(sql_variables=SimpleNamespace(logger=LOGGER))
    elapsed, counts = check_tables_data(variables, [], None)
    assert elapsed == timedelta(0)
    assert not counts


def test_check_table_metadata(tmp_path):
    """check_table_metadata writes diff to file and updates progress"""
    diff = pd.DataFrame({'column_name': ['a']})
    variables = make_variables(tmp_path, diff)
    progress = FakeProgressWindow()
    check_table_metadata('first', ['first'], variables, progress)
    assert (tmp_path / 'first.html').exists()
    assert ('schema_progress', 100) in progress.calls
    assert ('result_label', True) in progress.calls


def test_check_table_data(tmp_path):
    """check_table_data writes diff to file and updates progress"""
    diff = pd.DataFrame({'a': [1, 2]})
    variables = make_variables(tmp_path, diff)
    progress = FakeProgressWindow()
    check_table_data('first', ['first'], variables, progress)
    assert (tmp_path / 'first.html').exists()
    assert ('data_progress', 100) in progress.calls
    assert ('result_label', True) in progress.calls


def test_check_table_data_no_diff(tmp_path):
    """check_table_data does not write file when tables are equal"""
    variables = make_variables(tmp_path, pd.DataFrame())
    progress = FakeProgressWindow()
    check_table_data('first', ['first'], variables, progress)
    assert not (tmp_path / 'first.html').exists()
    assert ('result_label', True) not in progress.calls


def test_check_table_metadata_no_diff(tmp_path):
    """check_table_metadata does not write file when schemas are equal"""
    variables = make_variables(tmp_path, pd.DataFrame())
    progress = FakeProgressWindow()
    check_table_metadata('first', ['first'], variables, progress)
    assert not (tmp_path / 'first.html').exists()
    assert ('result_label', True) not in progress.calls


def test_check_tables_metadata_progress(tmp_path):
    """Full loop over two tables reports 50% then 100%, writes both files, counts diffs"""
    diff = pd.DataFrame({'column_name': ['a']})
    variables = make_variables(tmp_path, diff)
    progress = FakeProgressWindow()
    elapsed, counts = check_tables_metadata(variables, ['first', 'second'], progress)
    assert (tmp_path / 'first.html').exists()
    assert (tmp_path / 'second.html').exists()
    assert ('schema_progress', 50) in progress.calls
    assert ('schema_progress', 100) in progress.calls
    assert counts == {'first': 1, 'second': 1}
    assert elapsed > timedelta(0)


def test_start_returns_summary(tmp_path):
    """start() returns per-table summary with schema and data diff counts"""
    diff = pd.DataFrame({'a': [1]})
    variables = make_variables(tmp_path, diff)
    summary = start(variables, None)
    assert summary == {'tables': {'first': {'schema_diff_rows': 1,
                                            'data_diff_rows': 1}}}


def test_start_summary_schema_disabled(tmp_path):
    """start() puts None for schema counts when schema checking is disabled"""
    diff = pd.DataFrame({'a': [1]})
    variables = make_variables(tmp_path, diff)
    variables.default_values.checks_customization = {'check_schema': False}
    summary = start(variables, None)
    assert summary == {'tables': {'first': {'schema_diff_rows': None,
                                            'data_diff_rows': 1}}}


def test_start_summary_empty_diff(tmp_path):
    """start() reports zero counts and no schema counts when diff is empty"""
    variables = make_variables(tmp_path, pd.DataFrame())
    summary = start(variables, None)
    assert summary == {'tables': {'first': {'schema_diff_rows': 0,
                                            'data_diff_rows': 0}}}


def test_completed_percent_clamps_and_caps_last():
    """Percent is clamped to 100 with many tables, last table is always 100%"""
    tables = [f'table_{i}' for i in range(150)]
    assert completed_percent(tables, 'table_99') == 67
    assert completed_percent(tables, 'table_149') == 100


def test_write_summary_creates_json(tmp_path):
    """write_summary dumps the comparing summary next to the reports"""
    variables = SimpleNamespace(
        system_config=SimpleNamespace(
            directories=SimpleNamespace(result_dir=f'{tmp_path}{os.sep}')),
        logger=LOGGER)
    summary = {'tables': {'first': {'schema_diff_rows': 1, 'data_diff_rows': 0}}}

    path = write_summary(variables, summary)

    assert path == f'{tmp_path}{os.sep}summary.json'
    with open(path, encoding='utf-8') as file:
        assert json.load(file) == summary
