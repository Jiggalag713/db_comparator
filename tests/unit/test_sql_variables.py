"""Module contains tests for configuration.sql_variables"""

import logging
from types import SimpleNamespace

from configuration.sql_variables import CompareOptions, SqlVariables, Tables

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


def test_resolve_key_columns_prefers_table_entry():
    """A table-specific entry beats the 'default' entry (#107)"""
    sql_variables = SqlVariables(LOGGER)
    keys = {"default": ["id"], "first": ["code"]}
    assert sql_variables.resolve_key_columns("first", ["code", "a"], keys) == ["code"]


def test_resolve_key_columns_falls_back_to_default():
    """Tables without their own entry use the 'default' keys (#107)"""
    sql_variables = SqlVariables(LOGGER)
    assert sql_variables.resolve_key_columns("other", ["id", "a"], {"default": ["id"]}) == ["id"]


def test_resolve_key_columns_drops_missing_with_warning(caplog):
    """Configured keys missing from comparable columns are dropped with a warning"""
    sql_variables = SqlVariables(LOGGER)
    keys = {"first": ["id", "ghost"]}
    with caplog.at_level(logging.WARNING):
        result = sql_variables.resolve_key_columns("first", ["id", "a"], keys)
    assert result == ["id"]
    assert any("ghost" in record.getMessage() for record in caplog.records)


def test_resolve_key_columns_none_cases():
    """No keys, non-dict keys, or empty entry → plain EXCEPT ALL fallback"""
    sql_variables = SqlVariables(LOGGER)
    assert sql_variables.resolve_key_columns("first", ["id"], None) is None
    assert sql_variables.resolve_key_columns("first", ["id"], {}) is None
    assert sql_variables.resolve_key_columns("first", ["id"], "nope") is None
    assert sql_variables.resolve_key_columns("first", ["id"], {"first": []}) is None


def test_compare_data_pk_path(monkeypatch):
    """Key columns route the diff through get_pk_tables_diff and prepend Change (#107)"""
    actual: dict = {}

    def fake_pk(run, limits):
        actual.update(
            table=run.table,
            columns=run.columns,
            keys=run.key_columns,
            batch_size=limits.batch_size,
            timeout_seconds=limits.timeout_seconds,
            is_cancelled=limits.is_cancelled,
        )
        return [("missing in test", 1, "a")]

    monkeypatch.setattr("configuration.sql_variables.df_compare_helper.get_pk_tables_diff", fake_pk)
    sql_variables = SqlVariables(LOGGER)
    for side in (sql_variables.prod, sql_variables.test):
        side.engine = SimpleNamespace()  # type: ignore[assignment]
    sql_variables.tables.all = {"first": ["id", "a"]}
    names, rows = sql_variables.compare_data(
        "first", options=CompareOptions(keys={"first": ["id"]}, batch_size=50)
    )
    assert names == ["Change", "id", "a"]
    assert rows == [("missing in test", 1, "a")]
    assert actual["table"] == "first" and actual["keys"] == ["id"]
    assert actual["batch_size"] == 50 and actual["timeout_seconds"] is None
    assert actual["is_cancelled"] is None


def test_compare_data_without_applicable_keys_uses_plain_diff(monkeypatch):
    """Keys that resolve to nothing fall back to the plain EXCEPT ALL engine (#107)"""

    def boom(*args, **kwargs):
        raise AssertionError("get_pk_tables_diff must not run without applicable keys")

    monkeypatch.setattr("configuration.sql_variables.df_compare_helper.get_pk_tables_diff", boom)
    monkeypatch.setattr(
        "configuration.sql_variables.df_compare_helper.get_tables_diff",
        lambda prod, test, table, columns, logger: [],
    )
    sql_variables = SqlVariables(LOGGER)
    for side in (sql_variables.prod, sql_variables.test):
        side.engine = SimpleNamespace()  # type: ignore[assignment]
    sql_variables.tables.all = {"first": ["id", "a"]}
    names, rows = sql_variables.compare_data(
        "first", options=CompareOptions(keys={"first": ["ghost"]})
    )
    assert names == ["id", "a"] and not rows
