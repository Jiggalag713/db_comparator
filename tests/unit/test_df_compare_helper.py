"""Unit tests for comparison helpers."""

# pylint: disable=redefined-outer-name

import logging
from types import SimpleNamespace

import duckdb
import pytest

from helpers import df_compare_helper

LOGGER = logging.getLogger("db_comparator")


def make_diff_connection():
    """Create a DuckDB connection with two attached in-memory databases."""
    connection = duckdb.connect()
    connection.execute(f"ATTACH ':memory:' AS {df_compare_helper.PROD_REF} (TYPE duckdb)")
    connection.execute(f"ATTACH ':memory:' AS {df_compare_helper.TEST_REF} (TYPE duckdb)")
    return connection


def seed_table(connection, ref, name, rows):
    """Create a two-column table and insert the given rows."""
    connection.execute(f"CREATE TABLE {ref}.{name} (a INTEGER, b VARCHAR)")
    for row in rows:
        connection.execute(f"INSERT INTO {ref}.{name} VALUES (?, ?)", row)


class FakeResult:
    """Minimal result stub for SQLAlchemy execute calls."""

    def __init__(self, keys, rows):
        self._keys = keys
        self._rows = rows

    def keys(self):
        """Return column names."""
        return self._keys

    def fetchall(self):
        """Return all rows."""
        return self._rows


class FakeConnection:
    """Minimal connection stub capturing the executed query."""

    def __init__(self, result):
        self.result = result
        self.captured_query = None
        self.captured_params = None

    def execute(self, query, params=None):
        """Capture the query and return the prepared result."""
        self.captured_query = query
        self.captured_params = params
        return self.result

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False


def make_fake_engine(dialect, result):
    """Build a fake SQLAlchemy engine returning the given result."""
    return SimpleNamespace(
        dialect=SimpleNamespace(name=dialect), connect=lambda: FakeConnection(result)
    )


def make_instance(base, result):
    """Build a fake instance with credentials and a fake engine."""
    return SimpleNamespace(
        credentials=SimpleNamespace(base=base),
        engine=make_fake_engine("postgresql", result),
    )


def test_compute_diff_rows_differ():
    """Rows present on one side only must be reported."""
    connection = make_diff_connection()
    seed_table(connection, df_compare_helper.PROD_REF, "t1", [(1, "one"), (2, "two")])
    seed_table(connection, df_compare_helper.TEST_REF, "t1", [(1, "one"), (3, "three")])
    rows = df_compare_helper.compute_diff(connection, "t1", ["a", "b"])
    assert set(rows) == {(2, "two"), (3, "three")}
    connection.close()


def test_compute_diff_identical_tables():
    """Identical tables must produce no difference rows."""
    connection = make_diff_connection()
    seed_table(connection, df_compare_helper.PROD_REF, "t1", [(1, "one")])
    seed_table(connection, df_compare_helper.TEST_REF, "t1", [(1, "one")])
    assert not df_compare_helper.compute_diff(connection, "t1", ["a", "b"])
    connection.close()


def test_compute_diff_nulls_equal():
    """NULL values must be treated as equal on both sides."""
    connection = make_diff_connection()
    seed_table(connection, df_compare_helper.PROD_REF, "t1", [(1, None)])
    seed_table(connection, df_compare_helper.TEST_REF, "t1", [(1, None)])
    assert not df_compare_helper.compute_diff(connection, "t1", ["a", "b"])
    connection.close()


def test_compute_diff_null_against_value():
    """A row with NULL must differ from a row with a value in the same column."""
    connection = make_diff_connection()
    seed_table(connection, df_compare_helper.PROD_REF, "t1", [(1, None)])
    seed_table(connection, df_compare_helper.TEST_REF, "t1", [(1, "two")])
    rows = df_compare_helper.compute_diff(connection, "t1", ["a", "b"])
    assert set(rows) == {(1, None), (1, "two")}
    connection.close()


def test_compute_diff_column_projection():
    """Only the requested columns take part in the comparison."""
    connection = make_diff_connection()
    seed_table(connection, df_compare_helper.PROD_REF, "t1", [(1, "x"), (2, "y")])
    seed_table(connection, df_compare_helper.TEST_REF, "t1", [(1, "other")])
    assert df_compare_helper.compute_diff(connection, "t1", ["a"]) == [(2,)]
    connection.close()


def test_compute_diff_rejects_unsafe_identifier():
    """Unsafe table names must be rejected before reaching SQL."""
    connection = make_diff_connection()
    with pytest.raises(ValueError):
        df_compare_helper.compute_diff(connection, "tab;le", ["a"])
    connection.close()


def test_build_diff_query_structure():
    """The query must be a symmetric difference with parenthesized sides."""
    query = df_compare_helper.build_diff_query("t1", ["a"])
    assert "(SELECT a FROM prod_ref.t1 EXCEPT SELECT a FROM test_ref.t1)" in query
    assert "(SELECT a FROM test_ref.t1 EXCEPT SELECT a FROM prod_ref.t1)" in query
    assert "UNION ALL" in query


def test_attach_string_mysql():
    """MySQL credentials must become a quoted connection URI."""
    credentials = SimpleNamespace(
        engine="mysql", host="h", port=3306, user="u", password="p@ss w", base="db"
    )
    assert df_compare_helper.attach_string(credentials) == "mysql://u:p%40ss+w@h:3306/db"


def test_attach_string_postgres():
    """Postgres credentials must become a libpq conninfo with quoted values."""
    credentials = SimpleNamespace(
        engine="postgres", host="h", port=5432, user="u", password="p'q", base="db"
    )
    attach = df_compare_helper.attach_string(credentials)
    assert "host='h'" in attach
    assert "port='5432'" in attach
    assert "user='u'" in attach
    assert "password='p\\'q'" in attach
    assert "dbname='db'" in attach


def test_attach_string_unknown_engine():
    """Unsupported engines must raise an error."""
    credentials = SimpleNamespace(
        engine="oracle", host="h", port=1, user="u", password="p", base="db"
    )
    with pytest.raises(ValueError):
        df_compare_helper.attach_string(credentials)


def test_get_tables_diff_unsupported_engine():
    """Unsupported engine must be logged and produce no rows."""

    class Logger:  # pylint: disable=too-few-public-methods
        """Logger stub capturing errors."""

        def __init__(self):
            self.errors = []

        def error(self, message, *args):
            """Capture error messages."""
            self.errors.append(message % args if args else message)

    logger = Logger()
    prod = SimpleNamespace(engine="oracle", host="h", port=1, user="u", password="p", base="db")
    test = SimpleNamespace(engine="mysql", host="h", port=1, user="u", password="p", base="db")
    assert not df_compare_helper.get_tables_diff(prod, test, "t1", ["a"], logger)
    assert logger.errors


def test_get_table_schema_dataframe_engine_none():
    """A missing engine must produce an empty result."""
    assert df_compare_helper.get_table_schema_dataframe("db", "t1", None, ["a"]) == ([], [])


def test_get_table_schema_dataframe_postgres_query():
    """Postgres metadata query must filter by catalog and public schema."""
    connection = FakeConnection(FakeResult(["column_name"], []))
    engine = SimpleNamespace(dialect=SimpleNamespace(name="postgresql"), connect=lambda: connection)
    names, rows = df_compare_helper.get_table_schema_dataframe(
        "mydb", "users", engine, ["column_name"]
    )
    assert names == ["column_name"]
    assert not rows
    sql = str(connection.captured_query)
    assert "table_catalog=:table_schema" in sql
    assert "table_schema='public'" in sql
    assert connection.captured_params == {"table_schema": "mydb", "table_name": "users"}


def test_get_table_schema_dataframe_mysql_query():
    """MySQL metadata query must filter by schema only."""
    connection = FakeConnection(FakeResult(["column_name"], [("varchar",)]))
    engine = SimpleNamespace(dialect=SimpleNamespace(name="mysql"), connect=lambda: connection)
    names, rows = df_compare_helper.get_table_schema_dataframe(
        "mydb", "users", engine, ["column_name"]
    )
    sql = str(connection.captured_query)
    assert "table_schema=:table_schema" in sql
    assert "table_catalog" not in sql
    assert names == ["column_name"]
    assert rows == [("varchar",)]


def test_get_schema_diff_symmetric_rows():
    """Schema diff must be the sorted symmetric difference of metadata rows."""
    prod = make_instance("my_prod_db", FakeResult(["column_name"], [("a",), ("b",)]))
    test = make_instance("my_test_db", FakeResult(["column_name"], [("b",), ("c",)]))
    names, rows = df_compare_helper.get_schema_diff(prod, test, "t1", ["column_name"], LOGGER)
    assert names == ["column_name"]
    assert rows == [("a",), ("c",)]


def test_get_schema_diff_missing_engine():
    """A missing engine on one side must report the other side as the diff."""
    prod = make_instance("my_prod_db", FakeResult(["column_name"], [("a",)]))
    test = make_instance("my_test_db", FakeResult(["column_name"], []))
    test.engine = None
    _names, rows = df_compare_helper.get_schema_diff(prod, test, "t1", ["column_name"], LOGGER)
    assert rows == [("a",)]
