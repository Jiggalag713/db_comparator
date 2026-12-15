"""Module contains tests for df_compare_helper"""

# (pytest fixture names repeat in test signatures)
# pylint: disable=redefined-outer-name
import logging
from types import SimpleNamespace

import pandas as pd
import pytest
from sqlalchemy import create_engine, text

from helpers import df_compare_helper

LOGGER = logging.getLogger("test_df_compare_helper")


@pytest.fixture()
def sqlite_engine():
    """Returns in-memory sqlite engine with two filled tables"""
    engine = create_engine("sqlite://")
    with engine.begin() as conn:
        conn.execute(text("create table first (a int, b text)"))
        conn.execute(text("insert into first values (1, 'one'), (2, 'two')"))
        conn.execute(text("create table second (a int)"))
        conn.execute(text("insert into second values (1)"))
    return engine


def test_get_table_data_dataframe(sqlite_engine):
    """get_table_data_dataframe reads all rows of table"""
    actual = df_compare_helper.get_table_data_dataframe("first", sqlite_engine, LOGGER)
    expected = pd.DataFrame({"a": [1, 2], "b": ["one", "two"]})
    assert actual.equals(expected), f"AR is {actual} ER is {expected}"


def test_get_table_data_dataframe_engine_none():
    """get_table_data_dataframe returns empty dataframe for None engine"""
    actual = df_compare_helper.get_table_data_dataframe("first", None, LOGGER)
    assert actual.empty


def test_get_table_data_dataframe_unsafe_name(sqlite_engine):
    """get_table_data_dataframe rejects unsafe table name"""
    with pytest.raises(ValueError):
        df_compare_helper.get_table_data_dataframe("first; drop table first", sqlite_engine, LOGGER)


def test_get_table_schema_dataframe_unsafe_column(sqlite_engine):
    """get_table_schema_dataframe rejects unsafe column name"""
    with pytest.raises(ValueError):
        df_compare_helper.get_table_schema_dataframe(
            "prod", "first", sqlite_engine, ["a; drop table first"]
        )


def test_get_dataframes_diff_rows():
    """get_dataframes_diff returns symmetric diff of rows"""
    prod = pd.DataFrame({"a": [1, 2], "b": ["one", "two"]})
    test = pd.DataFrame({"a": [1, 3], "b": ["one", "three"]})
    actual = df_compare_helper.get_dataframes_diff(prod, test, LOGGER)
    actual_rows = {tuple(row) for row in actual.astype(str).values.tolist()}
    expected_rows = {("2", "two"), ("3", "three")}
    assert actual_rows == expected_rows, f"AR is {actual_rows} ER is {expected_rows}"


def test_get_dataframes_diff_identical():
    """get_dataframes_diff returns empty dataframe for identical dataframes"""
    prod = pd.DataFrame({"a": [1, 2], "b": ["one", "two"]})
    test = pd.DataFrame({"a": [1, 2], "b": ["one", "two"]})
    actual = df_compare_helper.get_dataframes_diff(prod, test, LOGGER)
    assert actual.empty


def test_get_dataframes_diff_empty():
    """get_dataframes_diff treats empty dataframe as diff source"""
    actual = df_compare_helper.get_dataframes_diff(pd.DataFrame({"a": [1]}), pd.DataFrame(), LOGGER)
    assert len(actual) == 1, f"AR is {len(actual)} ER is 1"


def test_get_dataframes_diff_column_mismatch():
    """get_dataframes_diff aligns rows by union of columns for different column sets"""
    prod = pd.DataFrame({"a": [1]})
    test = pd.DataFrame({"a": [1], "b": ["x"]})
    actual = df_compare_helper.get_dataframes_diff(prod, test, LOGGER)
    assert len(actual) == 2, f"AR is {len(actual)} ER is 2"


def test_get_table_data_dataframe_excluded_columns(sqlite_engine):
    """get_table_data_dataframe drops excluded columns present in the table"""
    actual = df_compare_helper.get_table_data_dataframe(
        "first", sqlite_engine, LOGGER, excluded_columns=["b", "missing.col"]
    )
    assert list(actual.columns) == ["a"], f'AR is {list(actual.columns)} ER is ["a"]'


def test_get_metadata_dataframe_diff_uses_configured_base(monkeypatch):
    """Schema query must filter information_schema by configured base name,
    not by hardcoded 'prod'/'test'"""
    captured = []

    def fake_get_schema(instance_type, _table, _engine, _columns):
        captured.append(instance_type)
        return pd.DataFrame()

    monkeypatch.setattr(df_compare_helper, "get_table_schema_dataframe", fake_get_schema)
    prod = SimpleNamespace(credentials=SimpleNamespace(base="my_prod_db"), engine=None)
    test = SimpleNamespace(credentials=SimpleNamespace(base="my_test_db"), engine=None)
    df_compare_helper.get_metadata_dataframe_diff(prod, test, "table1", [], LOGGER)
    assert set(captured) == {
        "my_prod_db",
        "my_test_db",
    }, f'AR is {captured} ER is ["my_prod_db", "my_test_db"]'


def test_validate_identifier_accepts_safe_names():
    """Safe identifiers pass through unchanged"""
    assert df_compare_helper.validate_identifier("first", "table") == "first"
    assert df_compare_helper.validate_identifier("a_b$c1", "column") == "a_b$c1"


def test_validate_identifier_rejects_unsafe_names():
    """Identifiers with anything beyond [A-Za-z0-9_$] are rejected"""
    for name in ("tab;le", "a b", "x'; drop table", ""):
        with pytest.raises(ValueError):
            df_compare_helper.validate_identifier(name, "table")


def test_validate_identifier_rejects_trailing_newline():
    """Trailing newline is not silently allowed (fullmatch guard)"""
    with pytest.raises(ValueError):
        df_compare_helper.validate_identifier("name\n", "table")


def test_quote_char_by_dialect():
    """quote_char picks backtick for mysql and double quote otherwise"""

    def fake_engine(name):
        return SimpleNamespace(dialect=SimpleNamespace(name=name))

    assert df_compare_helper.quote_char(fake_engine("mysql")) == "`"
    assert df_compare_helper.quote_char(fake_engine("postgresql")) == '"'
    assert df_compare_helper.quote_char(fake_engine("sqlite")) == '"'


def test_get_table_schema_dataframe_postgres_query(monkeypatch):
    """postgres metadata query filters by table_catalog and public schema"""
    captured: dict = {}

    class FakeConnection:
        """Context-manager stand-in for a sqlalchemy connection"""

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    def fake_read_sql(sql, **kwargs):
        captured["sql"] = str(sql)
        captured["params"] = kwargs.get("params")
        return pd.DataFrame()

    fake_engine = SimpleNamespace(
        dialect=SimpleNamespace(name="postgresql"), connect=FakeConnection
    )
    monkeypatch.setattr(pd, "read_sql", fake_read_sql)
    df_compare_helper.get_table_schema_dataframe("mydb", "users", fake_engine, ["col1"])
    assert "table_catalog=:table_schema" in captured["sql"]
    assert "table_schema='public'" in captured["sql"]
    assert captured["params"] == {"table_schema": "mydb", "table_name": "users"}
