"""Module contains tests for sql_helper"""

import logging
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from sqlalchemy import Column, Integer, Table, create_engine, exc, text
from sqlalchemy.engine import Engine
from sqlalchemy.schema import MetaData

from helpers import sql_helper
from helpers.sql_helper import (
    ConnectionOptions,
    SqlAlchemyHelper,
    SqlCredentials,
    get_dialect,
    normalize_engine,
)

LOGGER = logging.getLogger("test_sql_helper")


def make_helper(credentials) -> SqlAlchemyHelper:
    """Creates SqlAlchemyHelper instance without calling __init__"""
    helper = SqlAlchemyHelper.__new__(SqlAlchemyHelper)
    helper.credentials = credentials
    helper.logger = LOGGER
    return helper


def test_get_engine_full():
    """get_engine builds engine with escaped credentials and database"""
    credentials = SqlCredentials(
        host="127.0.0.1", port="3306", user="user", password="p@ss/w:rd", base="test_db"
    )
    engine = make_helper(credentials).get_engine()
    assert isinstance(engine, Engine)
    assert engine.url.host == "127.0.0.1"
    assert engine.url.port == 3306
    assert engine.url.database == "test_db"
    assert engine.url.username == "user"
    assert engine.url.password == "p@ss/w:rd"


def test_get_engine_expands_env_password(monkeypatch):
    """${VAR} in the configured password is expanded at engine build time (issue #108)"""
    monkeypatch.setenv("SECRET_DB_PASS", "s3cret")
    credentials = SqlCredentials(
        host="127.0.0.1", port="3306", user="user", password="${SECRET_DB_PASS}", base="test_db"
    )
    engine = make_helper(credentials).get_engine()
    assert isinstance(engine, Engine)
    assert engine.url.password == "s3cret"


def test_get_engine_mysql_connect_args_readonly(monkeypatch):
    """MySQL engines force a read-only session via init_command (issue #126)"""
    captured: dict = {}

    def fake_create_engine(url, **kwargs):
        """Records create_engine kwargs instead of building a real engine."""
        captured["url"] = url
        captured["kwargs"] = kwargs
        return MagicMock()

    monkeypatch.setattr(sql_helper, "create_engine", fake_create_engine)
    credentials = SqlCredentials(host="h", port="3306", user="u", password="p", base="db")
    make_helper(credentials).get_engine()
    assert captured["kwargs"]["connect_args"] == {
        "init_command": "SET SESSION TRANSACTION READ ONLY"
    }


def test_get_engine_postgres_connect_args_readonly(monkeypatch):
    """Postgres engines force read-only transactions via libpq options (issue #126)"""
    captured: dict = {}

    def fake_create_engine(_url, **kwargs):
        """Records create_engine kwargs instead of building a real engine."""
        captured["kwargs"] = kwargs
        return MagicMock()

    monkeypatch.setattr(sql_helper, "create_engine", fake_create_engine)
    credentials = SqlCredentials(
        engine="postgres", host="h", port="5432", user="u", password="p", base="db"
    )
    make_helper(credentials).get_engine()
    assert captured["kwargs"]["connect_args"] == {"options": "-c default_transaction_read_only=on"}


def test_get_engine_postgres_search_path_connect_args(monkeypatch):
    """A non-public pg schema extends libpq options with search_path (issue #135)"""
    captured: dict = {}

    def fake_create_engine(_url, **kwargs):
        """Records create_engine kwargs instead of building a real engine."""
        captured["kwargs"] = kwargs
        return MagicMock()

    monkeypatch.setattr(sql_helper, "create_engine", fake_create_engine)
    credentials = SqlCredentials(
        engine="postgres",
        host="h",
        port="5432",
        user="u",
        password="p",
        base="db",
        options=ConnectionOptions(schema="analytics"),
    )
    make_helper(credentials).get_engine()
    assert captured["kwargs"]["connect_args"] == {
        "options": "-c default_transaction_read_only=on -c search_path=analytics,public"
    }


def test_validated_pg_schema(caplog):
    """Only lowercase plain identifiers pass; invalid values warn and fall back"""
    assert sql_helper.validated_pg_schema("analytics") == "analytics"
    assert sql_helper.validated_pg_schema("my_schema") == "my_schema"
    assert sql_helper.validated_pg_schema("") == ""
    with caplog.at_level(logging.WARNING):
        assert sql_helper.validated_pg_schema("1bad", LOGGER) == ""
        assert sql_helper.validated_pg_schema("with space", LOGGER) == ""
        assert sql_helper.validated_pg_schema("MySchema", LOGGER) == ""
        assert sql_helper.validated_pg_schema("a" * 70, LOGGER) == ""
    assert "not a lowercase plain identifier" in caplog.text
    assert "longer than 63 characters" in caplog.text


def test_schema_search_path():
    """search_path is schema-first with public fallback; empty without schema"""
    assert (
        sql_helper.schema_search_path(SqlCredentials(options=ConnectionOptions(schema="analytics")))
        == "analytics,public"
    )
    assert sql_helper.schema_search_path(SqlCredentials()) == ""


def test_get_engine_mysql_tls_connect_args(monkeypatch):
    """MySQL ssl_ca enables certificate verification; connect_timeout is int (issue #127)"""
    captured: dict = {}

    def fake_create_engine(_url, **kwargs):
        """Records create_engine kwargs instead of building a real engine."""
        captured["kwargs"] = kwargs
        return MagicMock()

    monkeypatch.setattr(sql_helper, "create_engine", fake_create_engine)
    credentials = SqlCredentials(
        host="h",
        port="3306",
        user="u",
        password="p",
        base="db",
        options=ConnectionOptions(ssl_ca="/ca.pem", connect_timeout="7"),
    )
    make_helper(credentials).get_engine()
    assert captured["kwargs"]["connect_args"] == {
        "init_command": "SET SESSION TRANSACTION READ ONLY",
        "ssl_ca": "/ca.pem",
        "ssl_verify_cert": True,
        "connect_timeout": 7,
    }


def test_get_engine_postgres_tls_connect_args(monkeypatch):
    """Postgres sslmode/sslrootcert/connect_timeout pass as libpq names (issue #127)"""
    captured: dict = {}

    def fake_create_engine(_url, **kwargs):
        """Records create_engine kwargs instead of building a real engine."""
        captured["kwargs"] = kwargs
        return MagicMock()

    monkeypatch.setattr(sql_helper, "create_engine", fake_create_engine)
    credentials = SqlCredentials(
        engine="postgres",
        host="h",
        port="5432",
        user="u",
        password="p",
        base="db",
        options=ConnectionOptions(sslmode="require", sslrootcert="/ca.pem", connect_timeout=10),
    )
    make_helper(credentials).get_engine()
    assert captured["kwargs"]["connect_args"] == {
        "options": "-c default_transaction_read_only=on",
        "sslmode": "require",
        "sslrootcert": "/ca.pem",
        "connect_timeout": 10,
    }


def test_connect_timeout_value(caplog):
    """connect_timeout parses ints and digit strings; invalid values are ignored (#127)"""
    assert sql_helper.connect_timeout_value(SqlCredentials()) is None
    assert (
        sql_helper.connect_timeout_value(
            SqlCredentials(options=ConnectionOptions(connect_timeout="15"))
        )
        == 15
    )
    assert (
        sql_helper.connect_timeout_value(
            SqlCredentials(options=ConnectionOptions(connect_timeout=10))
        )
        == 10
    )
    assert (
        sql_helper.connect_timeout_value(
            SqlCredentials(options=ConnectionOptions(connect_timeout=0))
        )
        is None
    )
    assert (
        sql_helper.connect_timeout_value(
            SqlCredentials(options=ConnectionOptions(connect_timeout=-3))
        )
        is None
    )
    with caplog.at_level(logging.WARNING, logger="test_sql_helper"):
        assert (
            sql_helper.connect_timeout_value(
                SqlCredentials(options=ConnectionOptions(connect_timeout="soon")), LOGGER
            )
            is None
        )
    assert "connect_timeout" in caplog.text


def test_get_engine_sqlite_ignores_tls(tmp_path):
    """sqlite engine builds fine even when TLS keys are present (issue #127)"""
    db_path = str(tmp_path / "x.db")
    Path(db_path).touch()
    credentials = SqlCredentials(
        base=db_path,
        engine="sqlite",
        options=ConnectionOptions(ssl_ca="/ca.pem", connect_timeout="5"),
    )
    engine = make_helper(credentials).get_engine()
    assert isinstance(engine, Engine)


def test_get_engine_sqlite_file(tmp_path):
    """sqlite engine needs only the base file path; empty port must not kill it (#110)"""
    db_path = str(tmp_path / "x.db")
    Path(db_path).touch()
    credentials = SqlCredentials(base=db_path, engine="sqlite")
    engine = make_helper(credentials).get_engine()
    assert isinstance(engine, Engine)
    assert engine.url.drivername == "sqlite+pysqlite"
    assert engine.url.database == db_path


def test_get_engine_sqlite_missing_file(tmp_path, caplog):
    """sqlite refuses a non-existent file instead of silently creating it (#110 review)"""
    db_path = str(tmp_path / "missing.db")
    with caplog.at_level(logging.ERROR, logger="test_sql_helper"):
        engine = make_helper(SqlCredentials(base=db_path, engine="sqlite")).get_engine()
    assert engine is None
    assert "does not exist" in caplog.text
    assert not Path(db_path).exists()


def test_get_engine_sqlite_requires_base(caplog):
    """sqlite without a base file path reports an error and yields no engine"""
    with caplog.at_level(logging.ERROR, logger="test_sql_helper"):
        engine = make_helper(SqlCredentials(engine="sqlite")).get_engine()
    assert engine is None
    assert "base to hold the database file path" in caplog.text


def test_sqlite_engine_connections_are_readonly(tmp_path):
    """Writes through comparator sqlite engines are rejected by the database (#126)"""
    db_path = str(tmp_path / "ro.db")
    seed = create_engine(f"sqlite:///{db_path}")
    with seed.begin() as connection:
        connection.execute(text("CREATE TABLE items (id INTEGER)"))
    seed.dispose()
    engine = make_helper(SqlCredentials(base=db_path, engine="sqlite")).get_engine()
    assert isinstance(engine, Engine)
    with engine.connect() as connection:
        assert connection.execute(text("SELECT count(*) FROM items")).scalar() == 0
    with pytest.raises(exc.OperationalError, match="readonly"):
        with engine.begin() as connection:
            connection.execute(text("INSERT INTO items VALUES (1)"))


def test_get_databases_sqlite_skips_base_check(tmp_path, caplog):
    """sqlite exposes the single 'main' schema; the file path is never in it (#110)"""
    db_path = str(tmp_path / "x.db")
    Path(db_path).touch()
    credentials = SqlCredentials(base=db_path, engine="sqlite")
    helper = make_helper(credentials)
    helper.engine = helper.get_engine()
    with caplog.at_level(logging.ERROR, logger="test_sql_helper"):
        db_list = helper.get_databases()
    assert db_list == ["main"]
    assert "is not found in database list" not in caplog.text


def test_get_tables_sqlite_reflects(tmp_path):
    """get_tables reflects sqlite tables through the sqlalchemy inspector"""
    db_path = str(tmp_path / "x.db")
    engine = create_engine(f"sqlite:///{db_path}")
    with engine.connect() as connection:
        connection.execute(text("create table stuff (id integer, name text)"))
        connection.commit()
    credentials = SqlCredentials(base=db_path, engine="sqlite")
    helper = make_helper(credentials)
    helper.engine = engine
    helper.meta = MetaData()
    tables = helper.get_tables()
    assert list(tables) == ["stuff"]
    assert tables["stuff"] == ["id", "name"]


def test_get_engine_without_base():
    """get_engine builds engine without database"""
    credentials = SqlCredentials(host="127.0.0.1", port="3306", user="user", password="pass")
    engine = make_helper(credentials).get_engine()
    assert isinstance(engine, Engine)
    assert engine.url.database is None
    assert engine.url.host == "127.0.0.1"


def test_get_engine_none():
    """get_engine returns None when some parameter is missing"""
    credentials = SqlCredentials(host="127.0.0.1")
    assert make_helper(credentials).get_engine() is None


def test_get_engine_invalid_port():
    """get_engine returns None for non-numeric port"""
    for bad_port in ("abc", ""):
        credentials = SqlCredentials(
            host="127.0.0.1", port=bad_port, user="user", password="pass", base="db"
        )
        assert make_helper(credentials).get_engine() is None, f"port={bad_port!r}"


def test_get_engine_int_port():
    """get_engine accepts integer port"""
    credentials = SqlCredentials(
        host="127.0.0.1", port=3306, user="user", password="pass", base="db"
    )
    engine = make_helper(credentials).get_engine()
    assert isinstance(engine, Engine)
    assert engine.url.port == 3306


def test_warming_up_disposes_and_resets_meta(monkeypatch):
    """warming_up disposes old engine and replaces MetaData (no stale tables)"""
    credentials = SqlCredentials(
        host="127.0.0.1", port="3306", user="user", password="pass", base="db"
    )
    helper = make_helper(credentials)
    old_engine = MagicMock()
    old_meta = MetaData()
    helper.engine = old_engine
    helper.meta = old_meta
    new_engine = MagicMock()
    monkeypatch.setattr(helper, "get_engine", lambda: new_engine)
    monkeypatch.setattr(helper, "get_databases", lambda: [])
    monkeypatch.setattr(helper, "get_tables", lambda: {})
    helper.warming_up()
    old_engine.dispose.assert_called_once()
    assert helper.engine is new_engine
    assert helper.meta is not old_meta
    assert isinstance(helper.meta, MetaData)


def test_get_tables_reflect_failure_returns_empty(tmp_path):
    """get_tables returns empty dict when reflection fails (no crash)"""
    credentials = SqlCredentials(
        host="127.0.0.1", port="3306", user="user", password="pass", base="db"
    )
    helper = make_helper(credentials)
    helper.engine = create_engine(f'sqlite:///{tmp_path / "db.sqlite3"}')
    helper.meta = MagicMock()
    helper.meta.reflect.side_effect = exc.SQLAlchemyError("boom")
    try:
        assert not helper.get_tables()
    finally:
        helper.engine.dispose()


def test_get_engine_postgres_dialect():
    """get_engine uses postgresql+psycopg driver for engine='postgres'"""
    credentials = SqlCredentials(
        host="127.0.0.1",
        port="5432",
        user="user",
        password="pass",
        base="db",
        engine="postgres",
    )
    engine = make_helper(credentials).get_engine()
    assert isinstance(engine, Engine)
    assert engine.url.drivername == "postgresql+psycopg"
    assert engine.url.database == "db"


def test_get_engine_unknown_engine_returns_none():
    """get_engine returns None for unsupported engine names"""
    credentials = SqlCredentials(
        host="127.0.0.1",
        port="5432",
        user="user",
        password="pass",
        base="db",
        engine="oracle",
    )
    assert make_helper(credentials).get_engine() is None


class FakePgConnection:
    """Fake connection returning canned pg_database rows"""

    def __init__(self, rows):
        self._rows = rows

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def execute(self, _query):
        """Returns self to allow chained fetchall"""
        return self

    def fetchall(self):
        """Returns the prepared rows"""
        return self._rows


def test_get_databases_postgres_lists_databases():
    """postgres database list comes from pg_database, not schema names (E11)"""
    helper = make_helper(
        SqlCredentials(host="h", port=5432, user="u", password="p", base="db", engine="postgres")
    )
    helper.engine = SimpleNamespace(  # type: ignore[assignment]
        connect=lambda: FakePgConnection([("db",), ("other",)])
    )
    assert helper.get_databases() == ["db", "other"]


def test_get_port_empty_string_is_silent(caplog):
    """Empty port is treated as absent without error logging (E13)"""
    helper = make_helper(SqlCredentials(host="h", port=""))
    with caplog.at_level(logging.ERROR):
        assert helper.get_port() is None
    assert not [record for record in caplog.records if record.levelno >= logging.ERROR]


def test_normalize_engine():
    """Engine names are lowercased, stripped and 'postgresql' aliased (U10)"""
    assert normalize_engine("PostgreSQL") == "postgres"
    assert normalize_engine(" MYSQL ") == "mysql"
    assert normalize_engine("oracle") == "oracle"
    assert normalize_engine(123) == 123


def test_get_dialect_normalizes_alias():
    """get_dialect resolves the 'postgresql' alias to the psycopg dialect"""
    credentials = SqlCredentials(host="h", port="5432", engine="PostgreSQL")
    assert get_dialect(credentials) == "postgresql+psycopg"


def test_get_engine_missing_password_is_none():
    """Port and dialect resolve, but empty password falls back to None"""
    credentials = SqlCredentials(host="127.0.0.1", port="3306", user="user")
    assert make_helper(credentials).get_engine() is None


def test_get_databases_mysql_lists_schemas(monkeypatch):
    """mysql database list comes from schema names inspection (E11)"""
    helper = make_helper(SqlCredentials(host="h", port="3306", user="u", password="p", base="db"))
    helper.engine = SimpleNamespace(  # type: ignore[assignment]
        connect=lambda: FakePgConnection([])
    )
    monkeypatch.setattr(
        "helpers.sql_helper.sqlalchemy.inspect",
        lambda _engine: SimpleNamespace(get_schema_names=lambda: ["db", "other"]),
    )
    assert helper.get_databases() == ["db", "other"]


def test_get_databases_mysql_base_not_found(monkeypatch, caplog):
    """Missing credentials.base in schema list is logged, list still returned"""
    helper = make_helper(
        SqlCredentials(host="h", port="3306", user="u", password="p", base="missing")
    )
    helper.engine = SimpleNamespace(  # type: ignore[assignment]
        connect=lambda: FakePgConnection([])
    )
    monkeypatch.setattr(
        "helpers.sql_helper.sqlalchemy.inspect",
        lambda _engine: SimpleNamespace(get_schema_names=lambda: ["db", "other"]),
    )
    with caplog.at_level(logging.ERROR):
        assert helper.get_databases() == ["db", "other"]
    assert "is not found" in caplog.text


def test_get_databases_engine_none():
    """get_databases returns empty list when engine was not created"""
    helper = make_helper(SqlCredentials(host="h", port="3306"))
    helper.engine = None
    assert helper.get_databases() == []


def test_get_tables_happy(tmp_path):
    """get_tables reflects metadata and returns table -> column names map"""
    helper = make_helper(SqlCredentials(host="h", port="3306", user="u", password="p", base="db"))
    helper.engine = create_engine(f'sqlite:///{tmp_path / "db.sqlite3"}')
    table = Table("t1", MetaData(), Column("a", Integer), Column("b", Integer))
    helper.meta = SimpleNamespace(  # type: ignore[assignment]
        reflect=lambda bind: None, tables={"t1": table}
    )
    try:
        assert helper.get_tables() == {"t1": ["a", "b"]}
    finally:
        helper.engine.dispose()


def test_get_tables_engine_not_engine():
    """get_tables returns empty dict when engine is not an Engine"""
    helper = make_helper(SqlCredentials(host="h", port="3306", user="u", password="p", base="db"))
    helper.engine = "not an engine"  # type: ignore[assignment]
    assert not helper.get_tables()


def test_get_tables_without_database():
    """Engine without database in URL yields no tables"""
    helper = make_helper(SqlCredentials(host="h", port="3306", user="u", password="p", base="db"))
    helper.engine = create_engine("sqlite://")
    helper.meta = MagicMock()
    try:
        assert not helper.get_tables()
    finally:
        helper.engine.dispose()
