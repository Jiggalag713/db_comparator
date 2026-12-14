"""Module contains tests for headless.py summary writing and exit codes"""
import json
import logging
import os
import sys
from types import SimpleNamespace

import headless

LOGGER = logging.getLogger('test_headless')


def make_variables(result_dir, prod_warming_up=None):
    """Builds variables mock with successful warming_up by default"""
    return SimpleNamespace(
        default_values=SimpleNamespace(),
        sql_variables=SimpleNamespace(
            prod=SimpleNamespace(warming_up=prod_warming_up or (lambda: None),
                                 tables={}),
            test=SimpleNamespace(warming_up=lambda: None, tables={}),
            tables=SimpleNamespace(get_compare=lambda: ['first'])),
        system_config=SimpleNamespace(
            logger=LOGGER,
            directories=SimpleNamespace(result_dir=f'{result_dir}{os.sep}')))


def run_main(tmp_path, monkeypatch, variables, summary=None):
    """Runs headless.main() with patched environment, returns exit code"""
    config_path = tmp_path / 'config.json'
    config_path.write_text('{}', encoding='utf-8')
    monkeypatch.setattr(headless, 'Variables', lambda: variables)
    monkeypatch.setattr(headless, 'start',
                        lambda variables_: summary or {'tables': {}})
    monkeypatch.setattr(sys, 'argv', ['headless.py', '--config', str(config_path)])
    return headless.main()


def test_main_writes_summary(tmp_path, monkeypatch):
    """main() writes summary.json into result directory and exits 0"""
    result_dir = tmp_path / 'results'
    result_dir.mkdir()
    variables = make_variables(result_dir)
    summary = {'tables': {'first': {'schema_diff_rows': 0, 'data_diff_rows': 1}}}
    assert run_main(tmp_path, monkeypatch, variables, summary) == 0
    written = json.loads((result_dir / 'summary.json').read_text(encoding='utf-8'))
    assert written == summary


def test_main_fails_when_connection_fails(tmp_path, monkeypatch):
    """main() returns 1 when warming_up raises"""
    def broken():
        raise ConnectionError('no database')
    variables = make_variables(tmp_path, prod_warming_up=broken)
    assert run_main(tmp_path, monkeypatch, variables) == 1


def test_main_fails_on_empty_table_list(tmp_path, monkeypatch):
    """main() returns 1 when there are no tables to compare"""
    variables = make_variables(tmp_path)
    variables.sql_variables.tables.get_compare = lambda: []
    assert run_main(tmp_path, monkeypatch, variables) == 1
