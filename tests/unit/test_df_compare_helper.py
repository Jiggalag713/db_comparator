"""Unit tests for comparison helpers."""

import logging
import sqlite3
from types import SimpleNamespace

import duckdb
import pytest
from sqlalchemy import create_engine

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


class FakeDuckConnection:
    """DuckDB connection stub whose execute always fails, close is tracked."""

    def __init__(self):
        self.closed = False

    def execute(self, _query):
        """Raise as a real ATTACH/connection failure would."""
        raise duckdb.Error("attach failed")

    def close(self):
        """Track closing."""
        self.closed = True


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


def test_validate_identifier_allows_legal_names():
    """Spaces, hyphens, unicode and dollar are legal (they get quoted)."""
    for name in ["first", "a_b$c1", "order-items", "First Name", "первая таблица"]:
        assert df_compare_helper.validate_identifier(name) == name


def test_validate_identifier_rejects_dangerous_names():
    """Empty names, backticks, NUL and line breaks must be rejected."""
    for name in ["", "tab`le", "name\n", "tab\x00le"]:
        with pytest.raises(ValueError):
            df_compare_helper.validate_identifier(name)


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


def test_compute_diff_reserved_word_table():
    """Reserved-word table names must work thanks to double-quoting."""
    connection = make_diff_connection()
    seed_table(connection, df_compare_helper.PROD_REF, '"order"', [(1, "x"), (2, "y")])
    seed_table(connection, df_compare_helper.TEST_REF, '"order"', [(1, "x")])
    assert df_compare_helper.compute_diff(connection, "order", ["a"]) == [(2,)]
    connection.close()


def test_compute_diff_reports_multiplicity_drift():
    """A row repeated a different number of times must be reported (EXCEPT ALL)."""
    connection = make_diff_connection()
    seed_table(connection, df_compare_helper.PROD_REF, "t1", [(1, None)] * 3)
    seed_table(connection, df_compare_helper.TEST_REF, "t1", [(1, None)] * 2)
    assert df_compare_helper.compute_diff(connection, "t1", ["a", "b"]) == [(1, None)]
    connection.close()


def test_compute_diff_rejects_unsafe_identifier():
    """Names with backticks must be rejected before reaching SQL."""
    connection = make_diff_connection()
    with pytest.raises(ValueError):
        df_compare_helper.compute_diff(connection, "tab`le", ["a"])
    connection.close()


def test_build_diff_query_structure():
    """The query must be a quoted symmetric difference with EXCEPT ALL sides."""
    query = df_compare_helper.build_diff_query("t1", ["a"])
    assert '(SELECT "a" FROM prod_ref."t1" EXCEPT ALL SELECT "a" FROM test_ref."t1")' in query
    assert '(SELECT "a" FROM test_ref."t1" EXCEPT ALL SELECT "a" FROM prod_ref."t1")' in query
    assert "UNION ALL" in query


def test_build_diff_query_schema_three_part():
    """A non-empty schema makes both table refs three-part (issue #135)."""
    query = df_compare_helper.build_diff_query("t1", ["a"], schema="analytics")
    assert 'prod_ref."analytics"."t1"' in query
    assert 'test_ref."analytics"."t1"' in query


def test_attach_string_mysql():
    """MySQL credentials must become a percent-encoded connection URI."""
    credentials = SimpleNamespace(
        engine="mysql", host="h", port=3306, user="u", password="p@ss w", base="db"
    )
    assert df_compare_helper.attach_string(credentials) == "mysql://u:p%40ss%20w@h:3306/db"


def test_attach_string_mysql_quotes_db_name():
    """Database names with URI-special characters must be percent-encoded."""
    credentials = SimpleNamespace(
        engine="mysql", host="h", port=3306, user="u", password="p", base="a/b?c"
    )
    assert df_compare_helper.attach_string(credentials).endswith("/a%2Fb%3Fc")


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
    assert "sslmode" not in attach


def test_attach_string_mysql_tls():
    """mysql ssl_ca appends duckdb URI attributes with verify_ca (issue #127)"""
    credentials = SimpleNamespace(
        engine="mysql",
        host="h",
        port=3306,
        user="u",
        password="p",
        base="db",
        options=SimpleNamespace(ssl_ca="/ca dir/server.pem", connect_timeout="7"),
    )
    attach = df_compare_helper.attach_string(credentials)
    # connect_timeout is not rendered: the duckdb mysql extension has no
    # connect-timeout URI attribute (SQLAlchemy engines apply it instead)
    assert attach.endswith("?ssl-mode=verify_ca&ssl-ca=%2Fca%20dir%2Fserver.pem")
    assert "connect-timeout" not in attach


def test_attach_string_mysql_no_tls_keeps_plain_uri():
    """Without TLS keys the URI stays exactly as before (issue #127)"""
    credentials = SimpleNamespace(
        engine="mysql", host="h", port=3306, user="u", password="p", base="db"
    )
    attach = df_compare_helper.attach_string(credentials)
    assert attach == "mysql://u:p@h:3306/db"


def test_attach_string_postgres_tls():
    """Postgres sslmode/sslrootcert/connect_timeout join the libpq conninfo (issue #127)"""
    credentials = SimpleNamespace(
        engine="postgres",
        host="h",
        port=5432,
        user="u",
        password="p",
        base="db",
        options=SimpleNamespace(sslmode="require", sslrootcert="/ca.pem", connect_timeout=10),
    )
    attach = df_compare_helper.attach_string(credentials)
    assert "sslmode='require'" in attach
    assert "sslrootcert='/ca.pem'" in attach
    assert "connect_timeout='10'" in attach


def test_attach_string_invalid_connect_timeout_skipped():
    """A non-digit connect_timeout is ignored in ATTACH strings (issue #127)"""
    credentials = SimpleNamespace(
        engine="postgres",
        host="h",
        port=5432,
        user="u",
        password="p",
        base="db",
        options=SimpleNamespace(sslmode="", sslrootcert="", connect_timeout="soon"),
    )
    assert "connect_timeout" not in df_compare_helper.attach_string(credentials)


def test_attach_string_unknown_engine():
    """Unsupported engines must raise an error."""
    credentials = SimpleNamespace(
        engine="oracle", host="h", port=1, user="u", password="p", base="db"
    )
    with pytest.raises(ValueError):
        df_compare_helper.attach_string(credentials)


def test_attach_string_mysql_expands_env_password(monkeypatch):
    """${VAR} in the password is expanded when building the ATTACH string."""
    monkeypatch.setenv("SECRET_DB_PASS", "s3cret")
    credentials = SimpleNamespace(
        engine="mysql", host="h", port=3306, user="u", password="${SECRET_DB_PASS}", base="db"
    )
    attach = df_compare_helper.attach_string(credentials)
    assert "s3cret" in attach
    assert "${" not in attach


def test_attach_string_postgres_expands_env_password(monkeypatch):
    """libpq conninfo also expands ${VAR} passwords."""
    monkeypatch.setenv("SECRET_DB_PASS", "s3cret")
    credentials = SimpleNamespace(
        engine="postgres", host="h", port=5432, user="u", password="${SECRET_DB_PASS}", base="db"
    )
    assert "password='s3cret'" in df_compare_helper.attach_string(credentials)


def test_get_tables_diff_unsupported_engine_raises():
    """Unsupported engine must raise instead of returning an empty diff."""
    prod = SimpleNamespace(engine="oracle", host="h", port=1, user="u", password="p", base="db")
    test = SimpleNamespace(engine="mysql", host="h", port=1, user="u", password="p", base="db")
    with pytest.raises(ValueError):
        df_compare_helper.get_tables_diff(prod, test, "t1", ["a"], LOGGER)


def test_get_tables_diff_attaching_failure_propagates(monkeypatch):
    """DuckDB failures (extension, connection, missing table) must propagate
    so callers never mistake a failed comparison for an empty difference."""
    fake_connection = FakeDuckConnection()
    monkeypatch.setattr(duckdb, "connect", lambda: fake_connection)
    prod = SimpleNamespace(engine="mysql", host="h", port=1, user="u", password="p", base="db")
    test = SimpleNamespace(engine="mysql", host="h", port=1, user="u", password="p", base="db")
    with pytest.raises(duckdb.Error):
        df_compare_helper.get_tables_diff(prod, test, "t1", ["a"], LOGGER)
    assert fake_connection.closed


def test_get_tables_diff_masks_password_in_attach_errors(monkeypatch):
    """ATTACH failures must not leak the plaintext password (issue #108)."""
    leak = duckdb.Error("Invalid connection string: mysql://u:s3cret@h:3306/db")

    def raise_leak(_query):
        """Simulate duckdb echoing the conninfo with the password."""
        raise leak

    fake_connection = FakeDuckConnection()
    fake_connection.execute = raise_leak  # type: ignore[method-assign]
    monkeypatch.setattr(duckdb, "connect", lambda: fake_connection)
    prod = SimpleNamespace(engine="mysql", host="h", port=1, user="u", password="s3cret", base="db")
    test = SimpleNamespace(engine="mysql", host="h", port=1, user="u", password="t-pass", base="db")
    with pytest.raises(duckdb.Error) as excinfo:
        df_compare_helper.get_tables_diff(prod, test, "t1", ["a"], LOGGER)
    message = str(excinfo.value)
    assert "s3cret" not in message
    assert "t-pass" not in message
    assert "***" in message
    assert fake_connection.closed


def test_get_tables_diff_returns_rows(monkeypatch):
    """A successful run must return compute_diff rows and close the connection."""
    fake_connection = FakeDuckConnection()

    def execute(_query):
        """No-op ATTACH, answer DESCRIBE with the test table columns."""
        return FakeResult(["column_name", "column_type"], [("a", "INTEGER")])

    fake_connection.execute = execute  # type: ignore[method-assign]
    monkeypatch.setattr(duckdb, "connect", lambda: fake_connection)
    monkeypatch.setattr(df_compare_helper, "compute_diff", lambda *_args: [(1, "d")])
    prod = SimpleNamespace(engine="mysql", host="h", port=1, user="u", password="p", base="db")
    test = SimpleNamespace(engine="mysql", host="h", port=1, user="u", password="p", base="db")
    assert df_compare_helper.get_tables_diff(prod, test, "t1", ["a"], LOGGER) == [(1, "d")]
    assert fake_connection.closed


def test_get_tables_diff_attaches_read_only(monkeypatch):
    """Both ATTACH statements must request READ_ONLY (issue #126)."""
    queries: list[str] = []
    fake_connection = FakeDuckConnection()

    def execute(query):
        """Records the query, answers DESCRIBE with the test table columns."""
        queries.append(query)
        return FakeResult(["column_name", "column_type"], [("a", "INTEGER")])

    fake_connection.execute = execute  # type: ignore[method-assign]
    monkeypatch.setattr(duckdb, "connect", lambda: fake_connection)
    monkeypatch.setattr(df_compare_helper, "compute_diff", lambda *_args: [])
    prod = SimpleNamespace(engine="mysql", host="h", port=1, user="u", password="p", base="db")
    test = SimpleNamespace(engine="mysql", host="h", port=1, user="u", password="p", base="db")
    df_compare_helper.get_tables_diff(prod, test, "t1", ["a"], LOGGER)
    attaches = [query for query in queries if "ATTACH" in query]
    assert len(attaches) == 2
    assert all("READ_ONLY" in query for query in attaches)


class AttachedFakeConnection:
    """Connection stub: ATTACH no-ops, DESCRIBE returns canned test columns."""

    def __init__(self, described):
        self._described = described
        self.closed = False

    def execute(self, query):
        """No-op ATTACH, answer DESCRIBE with the canned columns."""
        if not query.lstrip().upper().startswith("ATTACH"):
            return FakeResult(["column_name", "column_type"], self._described)
        return None

    def close(self):
        """Marks the connection closed."""
        self.closed = True


def test_get_tables_diff_skips_columns_missing_in_test(monkeypatch, caplog):
    """Columns missing from the test table skip the diff with a warning,
    instead of a duckdb binder error (it-tests regression)"""
    connection = AttachedFakeConnection([("a", "INTEGER"), ("b", "VARCHAR")])

    def boom(*_args):
        raise AssertionError("compute_diff must not run for missing columns")

    monkeypatch.setattr(duckdb, "connect", lambda: connection)
    monkeypatch.setattr(df_compare_helper, "compute_diff", boom)
    prod = SimpleNamespace(engine="mysql", host="h", port=1, user="u", password="p", base="db")
    test = SimpleNamespace(engine="mysql", host="h", port=1, user="u", password="p", base="db")
    with caplog.at_level(logging.WARNING):
        actual = df_compare_helper.get_tables_diff(prod, test, "t1", ["a", "c"], LOGGER)
    assert not actual
    assert connection.closed
    assert any("do not exist in the test table" in record.getMessage() for record in caplog.records)


def test_get_tables_diff_escapes_postgres_attach(monkeypatch):
    """Postgres conninfo carries libpq single quotes — ATTACH must SQL-escape them"""

    class RecordingFakeConnection:
        """Captures executed SQL instead of running it."""

        def __init__(self):
            self.queries: list = []
            self.closed = False

        def execute(self, query):
            """Records the query."""
            self.queries.append(query)

        def close(self):
            """Marks the connection closed."""
            self.closed = True

    connection = RecordingFakeConnection()
    monkeypatch.setattr(duckdb, "connect", lambda: connection)
    monkeypatch.setattr(df_compare_helper, "missing_test_columns", lambda *_args: [])
    monkeypatch.setattr(df_compare_helper, "compute_diff", lambda *_args: [])
    prod = SimpleNamespace(
        engine="postgres",
        host="postgres",
        port="5432",
        user="postgres",
        password="test1",
        base="prod",
    )
    test = SimpleNamespace(
        engine="postgres",
        host="postgres",
        port="5432",
        user="postgres",
        password="test1",
        base="test",
    )
    df_compare_helper.get_tables_diff(prod, test, "t1", ["a"], LOGGER)
    assert connection.queries[0] == (
        "ATTACH 'host=''postgres'' port=''5432'' user=''postgres'' "
        "password=''test1'' dbname=''prod''' AS prod_ref (TYPE postgres, READ_ONLY)"
    )
    assert connection.closed


def test_missing_test_columns_reflects_test_table():
    """missing_test_columns reads real columns via DESCRIBE on the attached catalog"""
    connection = make_diff_connection()
    seed_table(connection, df_compare_helper.TEST_REF, "t1", [(1, "x")])
    assert df_compare_helper.missing_test_columns(connection, "t1", ["a", "c"]) == ["c"]
    assert df_compare_helper.missing_test_columns(connection, "t1", ["a", "B"]) == []


def test_get_table_schema_dataframe_engine_none():
    """A missing engine must produce an empty result."""
    assert df_compare_helper.get_table_schema_dataframe("db", "t1", None, ["a"]) == ([], [])


def test_get_table_schema_dataframe_postgres_query():
    """Postgres metadata query filters by catalog and the bound schema."""
    connection = FakeConnection(FakeResult(["column_name"], []))
    engine = SimpleNamespace(dialect=SimpleNamespace(name="postgresql"), connect=lambda: connection)
    names, rows = df_compare_helper.get_table_schema_dataframe(
        "mydb", "users", engine, ["column_name"]
    )
    assert names == ["column_name"]
    assert not rows
    sql = str(connection.captured_query)
    assert "table_catalog=:table_catalog" in sql
    assert "table_schema=:pg_schema" in sql
    assert connection.captured_params == {
        "table_catalog": "mydb",
        "pg_schema": "public",
        "table_name": "users",
    }


def test_get_table_schema_dataframe_custom_schema():
    """A custom schema is bound instead of the public default (issue #135)."""
    connection = FakeConnection(FakeResult(["column_name"], []))
    engine = SimpleNamespace(dialect=SimpleNamespace(name="postgresql"), connect=lambda: connection)
    df_compare_helper.get_table_schema_dataframe(
        "mydb", "users", engine, ["column_name"], schema="analytics"
    )
    params = connection.captured_params
    assert params is not None
    assert params["pg_schema"] == "analytics"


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


def test_get_schema_diff_sorts_nulls_safely():
    """Sorting must not crash on rows mixing None and strings (COLUMN_DEFAULT)"""
    prod = make_instance("my_prod_db", FakeResult(["column_default"], [(None,)]))
    test = make_instance("my_test_db", FakeResult(["column_default"], [("NULL",)]))
    _names, rows = df_compare_helper.get_schema_diff(prod, test, "t1", ["column_default"], LOGGER)
    assert rows == [("NULL",), (None,)]


def test_diffable_columns_filters_identity_columns():
    """TABLE_CATALOG/TABLE_NAME are projected out of schema diffs (E6)"""
    columns = ["TABLE_CATALOG", "TABLE_NAME", "COLUMN_NAME", "table_name"]
    assert df_compare_helper.diffable_columns(columns) == ["COLUMN_NAME"]


def test_get_schema_diff_uses_diffable_columns(monkeypatch):
    """get_schema_diff passes filtered columns to the metadata query (E6)"""
    captured = {}

    def fake_get_schema(_instance_type, _table, _engine, columns, _schema="public"):
        captured["columns"] = columns
        return ["column_name"], [("a",)]

    monkeypatch.setattr(df_compare_helper, "get_table_schema_dataframe", fake_get_schema)
    prod = make_instance("my_prod_db", FakeResult(["column_name"], [("a",)]))
    test = make_instance("my_test_db", FakeResult(["column_name"], [("a",)]))
    df_compare_helper.get_schema_diff(prod, test, "t1", ["TABLE_NAME", "COLUMN_NAME"], LOGGER)
    assert captured["columns"] == ["COLUMN_NAME"]


def test_attach_string_normalizes_engine():
    """attach_string resolves the 'PostgreSQL' alias to the libpq branch (U10)"""
    credentials = SimpleNamespace(
        engine="PostgreSQL", host="h", port="5432", user="u", password="p", base="db"
    )
    assert df_compare_helper.attach_string(credentials).startswith("host=")


def test_build_pk_diff_query_shape():
    """PK query: two NOT EXISTS branches plus the updated JOIN branch (#107)"""
    query = df_compare_helper.build_pk_diff_query("t1", ["id", "name"], ["id"])
    assert query.count("UNION ALL") == 2
    assert "IS NOT DISTINCT FROM" in query
    assert query.count("missing in test") == 1
    assert query.count("missing in prod") == 1
    assert query.count("updated") == 1


def test_build_pk_diff_query_all_keys_skips_updated():
    """When every column is a key column the updated branch cannot exist (#107)"""
    query = df_compare_helper.build_pk_diff_query("t1", ["id"], ["id"])
    assert query.count("UNION ALL") == 1
    assert "updated" not in query


def test_build_pk_diff_query_schema_three_part():
    """A non-empty schema makes both PK table refs three-part (issue #135)"""
    query = df_compare_helper.build_pk_diff_query("t1", ["id"], ["id"], schema="analytics")
    assert 'prod_ref."analytics"."t1"' in query
    assert 'test_ref."analytics"."t1"' in query


def test_compute_pk_diff_classification():
    """Full outer join on keys classifies missing/updated rows; NULL keys match (#107).

    Updated rows report the prod-side column values."""
    connection = duckdb.connect()
    try:
        connection.execute("CREATE SCHEMA prod_ref")
        connection.execute("CREATE SCHEMA test_ref")
        connection.execute("CREATE TABLE prod_ref.t1 (id INT, name VARCHAR)")
        connection.execute("CREATE TABLE test_ref.t1 (id INT, name VARCHAR)")
        connection.execute(
            "INSERT INTO prod_ref.t1 VALUES (1, 'a'), (2, 'b'), (3, NULL), (NULL, 'n')"
        )
        connection.execute(
            "INSERT INTO test_ref.t1 VALUES (2, 'b2'), (3, 'x'), (4, 'd'), (NULL, 'n')"
        )
        rows = df_compare_helper.compute_pk_diff(connection, "t1", ["id", "name"], ["id"])
        assert sorted(rows) == [
            ("missing in prod", 4, "d"),
            ("missing in test", 1, "a"),
            ("updated", 2, "b"),
            ("updated", 3, None),
        ]
    finally:
        connection.close()


class FakePkCursor:
    """Cursor stub returning canned batches from fetchmany."""

    def __init__(self, batches):
        self._batches = list(batches)

    def fetchmany(self, _size):
        """Pop the next canned batch."""
        if not self._batches:
            return []
        return self._batches.pop(0)

    def fetchall(self):
        """Return everything at once."""
        rows = [row for batch in self._batches for row in batch]
        self._batches = []
        return rows


class PkFakeConnection:
    """Connection stub routing ATTACH/DESCRIBE/SELECT to canned answers."""

    def __init__(self, described, cursor):
        self._described = described
        self._cursor = cursor
        self.closed = False
        self.captured_query = None

    def execute(self, query):
        """ATTACH no-ops, DESCRIBE answers columns, SELECT returns the cursor."""
        upper = query.lstrip().upper()
        if upper.startswith("ATTACH"):
            return None
        if upper.startswith("DESCRIBE"):
            return FakeResult(["column_name", "column_type"], self._described)
        self.captured_query = query
        return self._cursor

    def close(self):
        """Marks the connection closed."""
        self.closed = True


def make_pk_creds():
    """Credentials stub for both sides of the PK diff."""
    return SimpleNamespace(engine="mysql", host="h", port=1, user="u", password="p", base="db")


def test_get_pk_tables_diff_streams_batches(monkeypatch):
    """batch_size streams rows via fetchmany until an empty batch (#107)"""
    cursor = FakePkCursor([[(1, "a")], [(2, "b")], []])
    connection = PkFakeConnection([("id", "INTEGER"), ("name", "VARCHAR")], cursor)
    monkeypatch.setattr(duckdb, "connect", lambda: connection)
    rows = df_compare_helper.get_pk_tables_diff(
        df_compare_helper.DiffRun(
            make_pk_creds(), make_pk_creds(), "t1", ["id", "name"], ["id"], LOGGER
        ),
        df_compare_helper.RunLimits(batch_size=10),
    )
    assert rows == [(1, "a"), (2, "b")]
    assert connection.closed


def test_get_pk_tables_diff_validates_identifiers(monkeypatch):
    """Unsafe identifiers are rejected before any connection is opened (#107 review)"""

    def fail_connect():
        """Must not be reached: validation happens before duckdb.connect."""
        raise AssertionError("connection must not be opened for unsafe identifiers")

    monkeypatch.setattr(duckdb, "connect", fail_connect)
    with pytest.raises(ValueError, match="Unsafe SQL identifier"):
        df_compare_helper.get_pk_tables_diff(
            df_compare_helper.DiffRun(
                make_pk_creds(), make_pk_creds(), "bad`name", ["id"], ["id"], LOGGER
            )
        )
    with pytest.raises(ValueError, match="Unsafe SQL identifier"):
        df_compare_helper.get_pk_tables_diff(
            df_compare_helper.DiffRun(
                make_pk_creds(), make_pk_creds(), "t1", ["id"], ["bad`key"], LOGGER
            )
        )


def test_get_pk_tables_diff_nonpositive_timeout_disabled(monkeypatch):
    """Non-positive timeout_seconds disables the deadline (#107 review)"""
    cursor = FakePkCursor([[(1, "a")], []])
    connection = PkFakeConnection([("id", "INTEGER"), ("name", "VARCHAR")], cursor)
    monkeypatch.setattr(duckdb, "connect", lambda: connection)
    rows = df_compare_helper.get_pk_tables_diff(
        df_compare_helper.DiffRun(
            make_pk_creds(), make_pk_creds(), "t1", ["id", "name"], ["id"], LOGGER
        ),
        df_compare_helper.RunLimits(timeout_seconds=-5),
    )
    assert rows == [(1, "a")]
    assert connection.closed


def test_get_pk_tables_diff_string_timeout_from_config(monkeypatch):
    """table_timeout arrives from the config as a string; it must not crash (#110)"""
    cursor = FakePkCursor([[(1, "a")], []])
    connection = PkFakeConnection([("id", "INTEGER"), ("name", "VARCHAR")], cursor)
    monkeypatch.setattr(duckdb, "connect", lambda: connection)
    rows = df_compare_helper.get_pk_tables_diff(
        df_compare_helper.DiffRun(
            make_pk_creds(), make_pk_creds(), "t1", ["id", "name"], ["id"], LOGGER
        ),
        df_compare_helper.RunLimits(timeout_seconds="10000"),
    )
    assert rows == [(1, "a")]
    assert connection.closed


def test_get_pk_tables_diff_timeout(monkeypatch):
    """Expired deadline raises TimeoutError and closes the connection (#107)"""
    cursor = FakePkCursor([[(1, "a")], [(2, "b")]])
    connection = PkFakeConnection([("id", "INTEGER"), ("name", "VARCHAR")], cursor)
    monkeypatch.setattr(duckdb, "connect", lambda: connection)
    monotonic_calls = {"count": 0}

    def fake_monotonic():
        """First call sets the deadline, later calls are past it."""
        monotonic_calls["count"] += 1
        return 0 if monotonic_calls["count"] == 1 else 100

    monkeypatch.setattr(df_compare_helper.time, "monotonic", fake_monotonic)
    with pytest.raises(TimeoutError):
        df_compare_helper.get_pk_tables_diff(
            df_compare_helper.DiffRun(
                make_pk_creds(), make_pk_creds(), "t1", ["id", "name"], ["id"], LOGGER
            ),
            df_compare_helper.RunLimits(batch_size=10, timeout_seconds=5),
        )
    assert connection.closed


def test_get_pk_tables_diff_cancelled(monkeypatch):
    """Cancelled runs raise ComparisonCancelled and close the connection (#107)"""
    connection = PkFakeConnection([("id", "INTEGER"), ("name", "VARCHAR")], FakePkCursor([[]]))
    monkeypatch.setattr(duckdb, "connect", lambda: connection)
    with pytest.raises(df_compare_helper.ComparisonCancelled):
        df_compare_helper.get_pk_tables_diff(
            df_compare_helper.DiffRun(
                make_pk_creds(), make_pk_creds(), "t1", ["id", "name"], ["id"], LOGGER
            ),
            df_compare_helper.RunLimits(is_cancelled=lambda: True),
        )
    assert connection.closed


def test_get_pk_tables_diff_skips_missing_columns(monkeypatch, caplog):
    """Requested key/compare columns missing in test skip the diff with a warning"""
    connection = PkFakeConnection([("id", "INTEGER")], FakePkCursor([[]]))
    monkeypatch.setattr(duckdb, "connect", lambda: connection)
    with caplog.at_level(logging.WARNING):
        rows = df_compare_helper.get_pk_tables_diff(
            df_compare_helper.DiffRun(
                make_pk_creds(), make_pk_creds(), "t1", ["id", "name"], ["id"], LOGGER
            )
        )
    assert not rows
    assert connection.closed
    assert any("do not exist in the test table" in record.getMessage() for record in caplog.records)


class QueuedResult:
    """Result stub with both fetchone and fetchall."""

    def __init__(self, rows):
        self._rows = rows

    def fetchone(self):
        """Return the first row or None."""
        return self._rows[0] if self._rows else None

    def fetchall(self):
        """Return all rows."""
        return self._rows


class QueuedConnection:
    """DuckDB connection stub returning queued results per execute call."""

    def __init__(self, results):
        self.results = list(results)
        self.queries = []

    def execute(self, query, _params=None):
        """Capture the query and pop the next queued result."""
        self.queries.append(query)
        return self.results.pop(0)

    def close(self):
        """No-op close."""


def test_get_differing_buckets_threads_schema(monkeypatch):
    """Checksum pass uses three-part names for a non-public schema (#135)"""
    connection = QueuedConnection(
        [QueuedResult([("id",), ("value",)]), QueuedResult([(2,)]), QueuedResult([])]
    )
    monkeypatch.setattr(df_compare_helper, "_attach_databases", lambda _prod, _test: connection)
    prod = SimpleNamespace(engine="postgres", options=SimpleNamespace(schema="analytics"))
    buckets, _ranges = df_compare_helper.get_differing_buckets(
        df_compare_helper.DiffRun(prod, prod, "t1", ["id", "value"], ["id"], LOGGER)
    )
    assert buckets == []
    assert 'prod_ref."analytics"."t1"' in connection.queries[1]
    assert 'prod_ref."analytics"."t1"' in connection.queries[2]
    assert 'test_ref."analytics"."t1"' in connection.queries[2]


def test_get_differing_buckets_defaults_to_public(monkeypatch):
    """Without pg_schema the checksum pass keeps the public schema (#135)"""
    connection = QueuedConnection(
        [QueuedResult([("id",), ("value",)]), QueuedResult([(2,)]), QueuedResult([])]
    )
    monkeypatch.setattr(df_compare_helper, "_attach_databases", lambda _prod, _test: connection)
    prod = SimpleNamespace(engine="postgres")
    df_compare_helper.get_differing_buckets(
        df_compare_helper.DiffRun(prod, prod, "t1", ["id", "value"], ["id"], LOGGER)
    )
    assert 'prod_ref."public"."t1"' in connection.queries[1]


def test_get_incremental_diff_threads_schema(monkeypatch):
    """Watermark diff and fresh-mark queries use the configured schema (#135)"""
    connection = QueuedConnection(
        [QueuedResult([("id",), ("value",)]), QueuedResult([]), QueuedResult([(7,)])]
    )
    monkeypatch.setattr(df_compare_helper, "_attach_databases", lambda _prod, _test: connection)
    prod = SimpleNamespace(engine="postgres", options=SimpleNamespace(schema="analytics"))
    rows, mark = df_compare_helper.get_incremental_diff(
        df_compare_helper.DiffRun(prod, prod, "t1", ["id", "value"], [], LOGGER), "id", 0
    )
    assert not rows
    assert mark == 7
    assert 'prod_ref."analytics"."t1"' in connection.queries[1]
    assert 'test_ref."analytics"."t1"' in connection.queries[1]
    assert 'prod_ref."analytics"."t1"' in connection.queries[2]


def test_get_bucket_diff_threads_schema(monkeypatch):
    """Bucket-restricted diff query uses the configured schema (#135)"""
    connection = QueuedConnection([QueuedResult([("id",), ("value",)]), QueuedResult([])])
    monkeypatch.setattr(df_compare_helper, "_attach_databases", lambda _prod, _test: connection)
    prod = SimpleNamespace(engine="postgres", options=SimpleNamespace(schema="analytics"))
    rows = df_compare_helper.get_bucket_diff(
        df_compare_helper.DiffRun(prod, prod, "t1", ["id", "value"], ["id"], LOGGER), 4, [1]
    )
    assert not rows
    assert 'prod_ref."analytics"."t1"' in connection.queries[1]
    assert 'test_ref."analytics"."t1"' in connection.queries[1]


def test_attach_string_sqlite():
    """sqlite ATTACH string is the raw database file path (#110)"""
    credentials = SimpleNamespace(engine="sqlite", base="C:/data/db.sqlite")
    assert df_compare_helper.attach_string(credentials) == "C:/data/db.sqlite"


def _make_sqlite_pair(tmp_path, prod_rows, test_rows):
    """Creates prod/test sqlite files with one two-column table, returns paths."""
    prod_path, test_path = str(tmp_path / "prod.db"), str(tmp_path / "test.db")
    for path, rows in ((prod_path, prod_rows), (test_path, test_rows)):
        connection = sqlite3.connect(path)
        connection.execute("CREATE TABLE t1 (id INTEGER, value TEXT)")
        connection.executemany("INSERT INTO t1 VALUES (?, ?)", rows)
        connection.commit()
        connection.close()
    return prod_path, test_path


def _skip_without_sqlite_extension():
    """Skips when the duckdb sqlite extension cannot be loaded (network-less CI)."""
    connection = duckdb.connect()
    try:
        connection.execute("LOAD sqlite")
    except duckdb.Error:
        pytest.skip("duckdb sqlite extension not available")
    finally:
        connection.close()


def test_get_tables_diff_sqlite_end_to_end(tmp_path):
    """Two sqlite files compare through ATTACH TYPE sqlite (#110)"""
    _skip_without_sqlite_extension()
    prod_path, test_path = _make_sqlite_pair(tmp_path, [(1, "a"), (2, "b")], [(1, "a")])
    connection = duckdb.connect()
    try:
        connection.execute(f"ATTACH '{prod_path}' AS {df_compare_helper.PROD_REF} (TYPE sqlite)")
        connection.execute(f"ATTACH '{test_path}' AS {df_compare_helper.TEST_REF} (TYPE sqlite)")
        assert df_compare_helper.compute_diff(connection, "t1", ["id", "value"]) == [(2, "b")]
    finally:
        connection.close()


def test_get_pk_tables_diff_sqlite_end_to_end(tmp_path):
    """PK-classified diff works through the sqlite catalog (#110)"""
    _skip_without_sqlite_extension()
    prod_path, test_path = _make_sqlite_pair(tmp_path, [(1, "x"), (2, "y")], [(1, "x2"), (2, "y")])
    prod = SimpleNamespace(engine="sqlite", base=prod_path)
    test = SimpleNamespace(engine="sqlite", base=test_path)
    rows = df_compare_helper.get_pk_tables_diff(
        df_compare_helper.DiffRun(prod, test, "t1", ["id", "value"], ["id"], LOGGER)
    )
    assert sorted(rows) == [("updated", 1, "x")]


def test_get_table_schema_dataframe_sqlite(tmp_path):
    """sqlite schema metadata comes from PRAGMA table_info mapping (#110)"""
    prod_path, _ = _make_sqlite_pair(tmp_path, [(1, "a")], [(1, "a")])
    engine = create_engine(f"sqlite:///{prod_path}")
    columns = ["COLUMN_NAME", "ORDINAL_POSITION", "IS_NULLABLE", "DATA_TYPE", "UNKNOWN_X"]
    names, rows = df_compare_helper.get_table_schema_dataframe("prod", "t1", engine, columns)
    assert names == columns
    assert rows == [("id", 1, "YES", "INTEGER", None), ("value", 2, "YES", "TEXT", None)]
