"""Module contains tests for configuration.sql_variables"""

import logging
from types import SimpleNamespace

from configuration.sql_variables import SqlVariables, Tables

LOGGER = logging.getLogger("test_sql_variables")


def test_compare_table_metadata_empty_columns(monkeypatch):
    """Empty schema column list must not reach SQL, returns empty diff (U5)"""

    def boom(*args, **kwargs):
        raise AssertionError("get_schema_diff must not be called with empty columns")

    monkeypatch.setattr("configuration.sql_variables.df_compare_helper.get_schema_diff", boom)
    sql_variables = SqlVariables(LOGGER)
    names, rows = sql_variables.compare_table_metadata("first", [])
    assert not names and not rows


def test_get_table_excluded_columns_table_scoped():
    """'table.column' applies to that table only, bare 'column' — to every table"""
    actual = SqlVariables.get_table_excluded_columns("first", ["first.b", "second.c", "d"])
    assert actual == ["b", "d"], f'AR is {actual} ER is ["b", "d"]'


def test_get_table_excluded_columns_empty():
    """Empty or missing excluded_columns produce empty list"""
    assert not SqlVariables.get_table_excluded_columns("first", None)
    assert not SqlVariables.get_table_excluded_columns("first", [])


def test_get_table_excluded_columns_non_str():
    """Non-string entries are coerced to str"""
    actual = SqlVariables.get_table_excluded_columns("first", [1, "a"])
    assert actual == ["1", "a"], f'AR is {actual} ER is ["1", "a"]'


def test_get_compare_excluded_takes_precedence():
    """Excluded tables must not be compared even when they are included"""
    tables = Tables(
        included={"a": [], "b": []}, excluded={"b": []}, all={"a": [], "b": [], "c": []}
    )
    assert tables.get_compare() == ["a"], f'AR is {tables.to_compare} ER is ["a"]'


def test_get_compare_only_excluded():
    """Without included, compare everything except excluded"""
    tables = Tables(excluded={"b": []}, all={"a": [], "b": [], "c": []})
    assert tables.get_compare() == ["a", "c"], f'AR is {tables.to_compare} ER is ["a", "c"]'


def test_get_compare_hard_excluded():
    """Hard-excluded tables are never compared"""
    tables = Tables(all={"a": [], "b": []}, hard_excluded={"b": []})
    assert tables.get_compare() == ["a"], f'AR is {tables.to_compare} ER is ["a"]'


def test_compare_table_metadata_happy(monkeypatch):
    """Happy path passes prod/test instances and columns to get_schema_diff"""
    actual: dict = {}

    def fake_diff(prod, test, table, columns, _logger):
        actual.update(prod=prod, test=test, table=table, columns=columns)
        return (["a"], {"schema_diff_rows": 1})

    monkeypatch.setattr("configuration.sql_variables.df_compare_helper.get_schema_diff", fake_diff)
    sql_variables = SqlVariables(LOGGER)
    names, rows = sql_variables.compare_table_metadata("first", ["a"])
    assert names == ["a"] and rows == {"schema_diff_rows": 1}
    assert actual["table"] == "first" and actual["columns"] == ["a"]
    assert actual["prod"] is sql_variables.prod and actual["test"] is sql_variables.test


def test_compare_data_engine_missing(monkeypatch):
    """Missing engine on either side aborts comparing with empty diff"""

    def boom(*args, **kwargs):
        raise AssertionError("get_tables_diff must not be called without engines")

    monkeypatch.setattr("configuration.sql_variables.df_compare_helper.get_tables_diff", boom)
    sql_variables = SqlVariables(LOGGER)
    sql_variables.prod.engine = None
    names, rows = sql_variables.compare_data("first")
    assert not names and not rows


def test_compare_data_no_columns(monkeypatch):
    """Table without reflected columns must not reach SQL, returns empty diff"""

    def boom(*args, **kwargs):
        raise AssertionError("get_tables_diff must not be called with empty columns")

    monkeypatch.setattr("configuration.sql_variables.df_compare_helper.get_tables_diff", boom)
    sql_variables = SqlVariables(LOGGER)
    for side in (sql_variables.prod, sql_variables.test):
        side.engine = SimpleNamespace()  # type: ignore[assignment]
    names, rows = sql_variables.compare_data("first")
    assert not names and not rows


def test_compare_data_happy(monkeypatch):
    """Happy path filters table-scoped excluded columns and calls get_tables_diff"""
    actual: dict = {}

    def fake_diff(prod_credentials, test_credentials, table, columns, _logger):
        actual.update(prod=prod_credentials, test=test_credentials, table=table, columns=columns)
        return {"data_diff_rows": 2}

    monkeypatch.setattr("configuration.sql_variables.df_compare_helper.get_tables_diff", fake_diff)
    sql_variables = SqlVariables(LOGGER)
    for side in (sql_variables.prod, sql_variables.test):
        side.engine = SimpleNamespace()  # type: ignore[assignment]
    sql_variables.tables.all = {"first": ["a", "b"]}
    names, rows = sql_variables.compare_data("first", ["first.a"])
    assert names == ["b"] and rows == {"data_diff_rows": 2}
    assert actual["table"] == "first" and actual["columns"] == ["b"]
    assert actual["prod"] is sql_variables.prod.credentials
