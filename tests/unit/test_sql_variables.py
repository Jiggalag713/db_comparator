"""Module contains tests for configuration.sql_variables"""
import logging

from configuration.sql_variables import SqlVariables, Tables

LOGGER = logging.getLogger('test_sql_variables')


def test_get_table_excluded_columns_table_scoped():
    """'table.column' applies to that table only, bare 'column' — to every table"""
    actual = SqlVariables.get_table_excluded_columns(
        'first', ['first.b', 'second.c', 'd'])
    assert actual == ['b', 'd'], f'AR is {actual} ER is ["b", "d"]'


def test_get_table_excluded_columns_empty():
    """Empty or missing excluded_columns produce empty list"""
    assert SqlVariables.get_table_excluded_columns('first', None) == []
    assert SqlVariables.get_table_excluded_columns('first', []) == []


def test_get_table_excluded_columns_non_str():
    """Non-string entries are coerced to str"""
    actual = SqlVariables.get_table_excluded_columns('first', [1, 'a'])
    assert actual == ['1', 'a'], f'AR is {actual} ER is ["1", "a"]'


def test_get_compare_excluded_takes_precedence():
    """Excluded tables must not be compared even when they are included"""
    tables = Tables(included={'a': [], 'b': []},
                    excluded={'b': []},
                    all={'a': [], 'b': [], 'c': []})
    assert tables.get_compare() == ['a'], f'AR is {tables.to_compare} ER is ["a"]'


def test_get_compare_only_excluded():
    """Without included, compare everything except excluded"""
    tables = Tables(excluded={'b': []}, all={'a': [], 'b': [], 'c': []})
    assert tables.get_compare() == ['a', 'c'], f'AR is {tables.to_compare} ER is ["a", "c"]'


def test_get_compare_hard_excluded():
    """Hard-excluded tables are never compared"""
    tables = Tables(all={'a': [], 'b': []}, hard_excluded={'b': []})
    assert tables.get_compare() == ['a'], f'AR is {tables.to_compare} ER is ["a"]'
