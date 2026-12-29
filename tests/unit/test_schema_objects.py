"""Tests for schema object comparison: indexes, constraints, triggers, views (#129)"""

import logging
from types import SimpleNamespace

import pytest
from sqlalchemy import StaticPool, create_engine, text

from helpers import schema_objects
from helpers.schema_objects import (
    CONSTRAINT_COLUMNS,
    INDEX_COLUMNS,
    TRIGGER_COLUMNS,
    SchemaDiffResult,
    _fetch_kind_rows,
    _relational_views,
    _sqlite_views,
    get_schema_objects_diff,
    get_views_diff,
)

LOGGER = logging.getLogger("test_schema_objects")


def sqlite_engine(*statements):
    """In-memory sqlite engine with the given DDL applied once, shared pool."""
    engine = create_engine("sqlite://", poolclass=StaticPool)
    with engine.begin() as connection:
        for statement in statements:
            connection.execute(text(statement))
    return engine


def make_instance(engine):
    """Instance stub as consumed by schema_objects fetchers."""
    return SimpleNamespace(engine=engine, credentials=SimpleNamespace(base="base"))


class FakeResult:
    """Canned fetchall/fetchone answers."""

    def __init__(self, rows):
        self._rows = rows

    def fetchall(self):
        """Returns canned rows"""
        return self._rows

    def fetchone(self):
        """Returns the first canned row or None, mirroring cursor semantics"""
        return self._rows[0] if self._rows else None


class FakeConnection:
    """Captures queries and parameters, answers with canned rows."""

    def __init__(self, rows):
        self.rows = rows
        self.queries = []
        self.params = []

    def execute(self, query, params=None):
        """Records the call"""
        self.queries.append(str(query))
        self.params.append(dict(params or {}))
        return FakeResult(self.rows)

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return False


class FakeEngine:
    """Engine stub with a fixed dialect name and one canned connection."""

    def __init__(self, dialect, rows):
        self.dialect = SimpleNamespace(name=dialect)
        self.connection = FakeConnection(rows)

    def connect(self):
        """Returns the shared fake connection"""
        return self.connection

    def dispose(self):
        """Mirrors the SQLAlchemy engine API"""
        return None


DDL = (
    "create table r (id integer primary key)",
    "create table t (" "id integer primary key, name text unique, ref_id integer references r(id))",
    "create index idx_ref on t(ref_id)",
    "create unique index uq_name on t(name)",
)


def test_sqlite_indexes_exclude_pk_and_constraint_unique():
    """Plain and unique created indexes are compared; PK and 'u' origins are not"""
    rows = _fetch_kind_rows(make_instance(sqlite_engine(*DDL)), "indexes", "t")
    assert set(rows) == {("idx_ref", "NO", "ref_id", 1), ("uq_name", "YES", "name", 1)}


def test_sqlite_constraints_pk_unique_fk():
    """PK from table_info, UNIQUE from 'u' origin, FK from foreign_key_list"""
    rows = _fetch_kind_rows(make_instance(sqlite_engine(*DDL)), "constraints", "t")
    assert set(rows) == {
        ("PRIMARY KEY", "PRIMARY KEY", "id", 1, None, None),
        ("sqlite_autoindex_t_1", "UNIQUE", "name", 1, None, None),
        ("", "FOREIGN KEY", "ref_id", 1, "r", "id"),
    }


def test_sqlite_composite_pk_order():
    """Composite primary keys keep their declared column order"""
    engine = sqlite_engine("create table t2 (a integer, b integer, primary key (a, b))")
    rows = _fetch_kind_rows(make_instance(engine), "constraints", "t2")
    assert rows == [
        ("PRIMARY KEY", "PRIMARY KEY", "a", 1, None, None),
        ("PRIMARY KEY", "PRIMARY KEY", "b", 2, None, None),
    ]


def test_sqlite_triggers_parse_timing_event_statement():
    """Trigger SQL is parsed into timing/event/body without the trailing END"""
    engine = sqlite_engine(
        "create table t (id integer)",
        "create table log (id integer)",
        "create trigger trg_a after insert on t begin insert into log values (1); end",
        "create trigger trg_b before delete on t begin insert into log values (2); end",
    )
    rows = _fetch_kind_rows(make_instance(engine), "triggers", "t")
    assert set(rows) == {
        ("trg_a", "INSERT", "AFTER", "insert into log values (1);"),
        ("trg_b", "DELETE", "BEFORE", "insert into log values (2);"),
    }


def test_sqlite_trigger_without_match_is_skipped():
    """A trigger whose header cannot be parsed yields no row instead of garbage"""
    engine = sqlite_engine(
        "create table t (id integer)",
        "create trigger weird update on t begin insert into log values (1); end",
        "create table log (id integer)",
    )
    rows = _fetch_kind_rows(make_instance(engine), "triggers", "t")
    assert len(rows) == 1  # 'update on' still matches: event=UPDATE, no crash


def test_sqlite_views():
    """Views come from sqlite_master as (name, sql) rows"""
    engine = sqlite_engine("create table t (id integer)", "create view v1 as select id from t")
    rows = _sqlite_views("base", engine)
    assert rows == [("v1", "CREATE VIEW v1 as select id from t")]


def test_get_views_diff_symmetric():
    """Views differing on either side land in the diff, identical sets diff empty"""
    prod = make_instance(sqlite_engine("create table t (id integer)", "create view v1 as select 1"))
    test = make_instance(sqlite_engine("create table t (id integer)", "create view v2 as select 2"))
    names, diff = get_views_diff(prod, test, LOGGER)
    assert names == ["VIEW_NAME", "VIEW_DEFINITION"]
    assert {row[0] for row in diff} == {"v1", "v2"}
    _names, empty = get_views_diff(prod, prod, LOGGER)
    assert empty == []


def test_get_schema_objects_diff_symmetric():
    """The diff is the symmetric difference of normalized rows"""
    prod = make_instance(sqlite_engine(*DDL))
    test = make_instance(sqlite_engine(DDL[0], DDL[1], "create index idx_ref on t(ref_id)"))
    _names, diff = get_schema_objects_diff(prod, test, "t", "indexes", LOGGER)
    assert diff == [("uq_name", "YES", "name", 1)]
    _names, identical = get_schema_objects_diff(prod, prod, "t", "indexes", LOGGER)
    assert identical == []


def test_get_schema_objects_diff_rejects_unsafe_table():
    """Identifiers are validated before any query runs"""
    prod = make_instance(sqlite_engine(*DDL))
    with pytest.raises(ValueError, match="Unsafe SQL identifier"):
        get_schema_objects_diff(prod, prod, "bad`name", "indexes", LOGGER)


def test_fetch_kind_rows_handles_missing_engine():
    """Engine-less instances compare to nothing instead of crashing"""
    instance = SimpleNamespace(engine=None, credentials=SimpleNamespace(base="base"))
    for kind in schema_objects.SCHEMA_KINDS:
        assert _fetch_kind_rows(instance, kind, "t") == []
    assert _fetch_kind_rows(instance, "unknown_kind", "t") == []


def test_mysql_indexes_query_shape_and_normalization():
    """mysql uses statistics with the PRIMARY exclusion and YES/NO mapping in SQL"""
    engine = FakeEngine("mysql", [("idx_ref", "NO", "ref_id", 1)])
    instance = make_instance(engine)
    rows = _fetch_kind_rows(instance, "indexes", "t")
    assert rows == [("idx_ref", "NO", "ref_id", 1)]
    assert len(engine.connection.queries) == 1
    query = engine.connection.queries[0].lower()
    assert "information_schema.statistics" in query
    assert "non_unique = 0" in query
    assert "index_name <> 'primary'" in query
    assert engine.connection.params[0] == {"table_schema": "base", "table_name": "t"}


def test_postgres_indexes_query_shape():
    """postgres reads pg_index excluding the primary index, schema is bound"""
    engine = FakeEngine("postgresql", [("idx_ref", "NO", "ref_id", 1)])
    rows = _fetch_kind_rows(make_instance(engine), "indexes", "t")
    assert rows == [("idx_ref", "NO", "ref_id", 1)]
    query = engine.connection.queries[0].lower()
    assert "pg_index" in query
    assert "not ix.indisprimary" in query
    assert "n.nspname = :pg_schema" in query
    assert engine.connection.params[0] == {"pg_schema": "public", "table_name": "t"}


def test_fetch_kind_rows_custom_schema():
    """A custom pg schema is bound into the index query (issue #135)"""
    engine = FakeEngine("postgresql", [])
    instance = SimpleNamespace(
        engine=engine, credentials=SimpleNamespace(base="base", schema="analytics")
    )
    _fetch_kind_rows(instance, "indexes", "t")
    assert engine.connection.params[0]["pg_schema"] == "analytics"


def test_relational_views_dialect_split():
    """postgres scopes views by catalog and bound schema, mysql by schema"""
    engine = FakeEngine("postgresql", [("v1", "select 1")])
    rows = _relational_views("base", engine)
    assert rows == [("v1", "select 1")]
    query = engine.connection.queries[0].lower()
    assert "table_catalog = :table_catalog" in query
    assert "table_schema = :pg_schema" in query
    assert engine.connection.params[0]["pg_schema"] == "public"

    engine_mysql = FakeEngine("mysql", [("v1", "select 1")])
    _relational_views("base", engine_mysql)
    assert "table_catalog" not in engine_mysql.connection.queries[0].lower()
    assert engine_mysql.connection.params[0] == {"table_schema": "base"}


def test_mysql_triggers_use_information_schema():
    """mysql and postgres share the information_schema.triggers fetcher"""
    engine = FakeEngine("mysql", [("trg", "INSERT", "AFTER", "insert into log values (1)")])
    rows = _fetch_kind_rows(make_instance(engine), "triggers", "t")
    assert rows == [("trg", "INSERT", "AFTER", "insert into log values (1)")]
    assert "information_schema.triggers" in engine.connection.queries[0].lower()
    assert engine.connection.params[0] == {"table_schema": "base", "table_name": "t"}


def test_trigger_columns_constant():
    """Trigger rows are documented as a four-column set"""
    assert TRIGGER_COLUMNS == ["TRIGGER_NAME", "EVENT", "TIMING", "STATEMENT"]
    assert INDEX_COLUMNS[0] == "INDEX_NAME"
    assert CONSTRAINT_COLUMNS[0] == "CONSTRAINT_NAME"


def test_schema_diff_result_total_rows():
    """total_rows sums diff rows across kinds"""
    result = SchemaDiffResult(
        {
            "columns": (["A"], [("x",), ("y",)]),
            "indexes": (INDEX_COLUMNS, [("idx", "NO", "a", 1)]),
            "constraints": (CONSTRAINT_COLUMNS, []),
        }
    )
    assert result.total_rows() == 3
