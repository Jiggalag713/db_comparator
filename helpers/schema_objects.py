"""Schema object comparison: indexes, constraints, triggers, views (issue #129).

Every fetcher normalizes its engine-specific metadata to a fixed column
set per kind, so the symmetric-difference machinery from the columns
comparison applies unchanged. sqlite CHECK constraints are not compared
(no pragma exposes them; parsing DDL is fragile) — same for expression
indexes and CHECK constraints on mysql, which also hide them from
information_schema joins. Views are compared at database level, not per
table."""

import re

from typing import Callable

from sqlalchemy import text

from helpers.df_compare_helper import _row_sort_key, validate_identifier
from helpers.sql_helper import validated_pg_schema

INDEX_COLUMNS = ["INDEX_NAME", "UNIQUE", "COLUMN_NAME", "SEQ_NO"]
CONSTRAINT_COLUMNS = [
    "CONSTRAINT_NAME",
    "TYPE",
    "COLUMN_NAME",
    "SEQ_NO",
    "REF_TABLE",
    "REF_COLUMN",
]
TRIGGER_COLUMNS = ["TRIGGER_NAME", "EVENT", "TIMING", "STATEMENT"]
VIEW_COLUMNS = ["VIEW_NAME", "VIEW_DEFINITION"]

SCHEMA_KINDS = ("indexes", "constraints", "triggers")

KIND_COLUMNS = {
    "indexes": INDEX_COLUMNS,
    "constraints": CONSTRAINT_COLUMNS,
    "triggers": TRIGGER_COLUMNS,
}

_SQLITE_TRIGGER_RE = re.compile(
    r"\b(?P<timing>BEFORE|AFTER|INSTEAD\s+OF)\s+"
    r"(?P<event>INSERT|UPDATE(\s+OF\s+.+?)?|DELETE)\s+ON\b",
    re.IGNORECASE,
)


def _quoted_sqlite_name(name: str) -> str:
    """Double-quotes a name for use inside a PRAGMA argument."""
    return '"' + str(name).replace('"', '""') + '"'


def _fetch(engine, query, params=None) -> list[tuple]:
    """Runs one query on a short-lived connection, returns tuple rows."""
    with engine.connect() as connection:
        return list(connection.execute(text(query), params or {}).fetchall())


def _rows_for_columns(columns: list[str], raw: list[tuple]) -> list[tuple]:
    """Maps already-ordered raw rows onto the fixed kind column set."""
    return [tuple(row[: len(columns)]) for row in raw]


# --- indexes ---------------------------------------------------------------


def _mysql_indexes(instance_type: str, table: str, engine):
    query = (
        "select index_name, case when non_unique = 0 then 'YES' else 'NO' end, "
        "column_name, seq_in_index from information_schema.statistics "
        "where table_schema = :table_schema and table_name = :table_name "
        "and index_name <> 'PRIMARY' order by index_name, seq_in_index"
    )
    return _rows_for_columns(
        INDEX_COLUMNS, _fetch(engine, query, {"table_schema": instance_type, "table_name": table})
    )


def _postgres_indexes(instance_type: str, table: str, engine, schema: str = "public"):
    del instance_type  # catalog is irrelevant; the schema binds into the query
    query = (
        "select i.relname, case when ix.indisunique then 'YES' else 'NO' end, "
        "a.attname, k.ord from pg_index ix "
        "join pg_class t on t.oid = ix.indrelid "
        "join pg_class i on i.oid = ix.indexrelid "
        "join pg_namespace n on n.oid = t.relnamespace "
        "cross join lateral unnest(ix.indkey) with ordinality as k(attnum, ord) "
        "join pg_attribute a on a.attrelid = t.oid and a.attnum = k.attnum "
        "where n.nspname = :pg_schema and t.relname = :table_name "
        "and not ix.indisprimary order by i.relname, k.ord"
    )
    return _rows_for_columns(
        INDEX_COLUMNS,
        _fetch(engine, query, {"pg_schema": schema, "table_name": table}),
    )


def _sqlite_indexes(instance_type: str, table: str, engine):
    del instance_type
    with engine.connect() as connection:
        listed = connection.execute(
            text(f"pragma index_list({_quoted_sqlite_name(table)})")
        ).fetchall()
        rows: list[tuple] = []
        for _seq, name, unique, origin, _partial in listed:
            if origin != "c":  # 'u'/'pk' are UNIQUE/PK constraints, not plain indexes
                continue
            infos = connection.execute(
                text(f"pragma index_info({_quoted_sqlite_name(name)})")
            ).fetchall()
            rows.extend(
                (name, "YES" if unique else "NO", column, seq + 1)
                for seq, _cid, column in infos
                if column is not None
            )
    return rows


# --- constraints -----------------------------------------------------------


def _mysql_constraints(instance_type: str, table: str, engine):
    query = (
        "select tc.constraint_name, tc.constraint_type, kcu.column_name, "
        "kcu.ordinal_position, kcu.referenced_table_name, kcu.referenced_column_name "
        "from information_schema.table_constraints tc "
        "join information_schema.key_column_usage kcu "
        "on tc.constraint_name = kcu.constraint_name "
        "and tc.table_schema = kcu.table_schema and tc.table_name = kcu.table_name "
        "where tc.table_schema = :table_schema and tc.table_name = :table_name "
        "and tc.constraint_type in ('PRIMARY KEY', 'UNIQUE', 'FOREIGN KEY') "
        "order by tc.constraint_name, kcu.ordinal_position"
    )
    return _rows_for_columns(
        CONSTRAINT_COLUMNS,
        _fetch(engine, query, {"table_schema": instance_type, "table_name": table}),
    )


def _postgres_constraints(instance_type: str, table: str, engine, schema: str = "public"):
    del instance_type  # catalog is irrelevant; the schema binds into the query
    query = (
        "select con.conname, case con.contype when 'p' then 'PRIMARY KEY' "
        "when 'u' then 'UNIQUE' else 'FOREIGN KEY' end, a.attname, k.ord, "
        "rt.relname, ra.attname from pg_constraint con "
        "join pg_class t on t.oid = con.conrelid "
        "join pg_namespace n on n.oid = t.relnamespace "
        "cross join lateral unnest(con.conkey) with ordinality as k(attnum, ord) "
        "left join pg_attribute a on a.attrelid = t.oid and a.attnum = k.attnum "
        "left join pg_class rt on rt.oid = con.confrelid "
        "left join unnest(con.confkey) with ordinality as fk(attnum, ford) "
        "on fk.ford = k.ord "
        "left join pg_attribute ra on ra.attrelid = rt.oid and ra.attnum = fk.attnum "
        "where n.nspname = :pg_schema and t.relname = :table_name "
        "and con.contype in ('p', 'u', 'f') order by con.conname, k.ord"
    )
    return _rows_for_columns(
        CONSTRAINT_COLUMNS,
        _fetch(engine, query, {"pg_schema": schema, "table_name": table}),
    )


def _sqlite_unique_rows(connection, quoted: str) -> list[tuple]:
    """UNIQUE constraints come from index_list entries with origin 'u'."""
    rows: list[tuple] = []
    for _seq, name, _unique, origin, _partial in connection.execute(
        text(f"pragma index_list({quoted})")
    ).fetchall():
        if origin != "u":
            continue
        infos = connection.execute(
            text(f"pragma index_info({_quoted_sqlite_name(name)})")
        ).fetchall()
        rows.extend(
            (name, "UNIQUE", column, seq_no + 1, None, None)
            for seq_no, _cid, column in infos
            if column is not None
        )
    return rows


def _sqlite_constraints(instance_type: str, table: str, engine):
    del instance_type
    quoted = _quoted_sqlite_name(table)
    with engine.connect() as connection:
        rows = [
            ("PRIMARY KEY", "PRIMARY KEY", name, pk, None, None)
            for _cid, name, _type, _notnull, _default, pk in connection.execute(
                text(f"pragma table_info({quoted})")
            ).fetchall()
            if pk
        ]
        for _id, seq, ref_table, ref_from, ref_to, *_rest in connection.execute(
            text(f"pragma foreign_key_list({quoted})")
        ).fetchall():
            rows.append(("", "FOREIGN KEY", ref_from, seq + 1, ref_table, ref_to))
        rows.extend(_sqlite_unique_rows(connection, quoted))
    return rows


# --- triggers --------------------------------------------------------------


def _trigger_query(dialect: str) -> str:
    """information_schema.triggers works for mysql and postgres alike."""
    where = (
        "where trigger_catalog = :table_catalog and trigger_schema = :pg_schema "
        "and event_object_table = :table_name"
        if dialect == "postgresql"
        else "where trigger_schema = :table_schema and event_object_table = :table_name"
    )
    return (
        "select trigger_name, event_manipulation, action_timing, action_statement "
        f"from information_schema.triggers {where} order by trigger_name"
    )


def _relational_triggers(instance_type: str, table: str, engine, schema: str = "public"):
    dialect = getattr(getattr(engine, "dialect", None), "name", "")
    params = (
        {"table_catalog": instance_type, "pg_schema": schema, "table_name": table}
        if dialect == "postgresql"
        else {"table_schema": instance_type, "table_name": table}
    )
    return _rows_for_columns(
        TRIGGER_COLUMNS,
        _fetch(engine, _trigger_query(dialect), params),
    )


def _sqlite_trigger_parts(sql: str) -> tuple[str, str, str]:
    """Best-effort split of a sqlite CREATE TRIGGER statement.

    sqlite stores only DDL text (no trigger metadata tables), so timing,
    event and body are extracted with a regex; unparseable parts are empty."""
    timing = event = statement = ""
    match = _SQLITE_TRIGGER_RE.search(sql)
    if match:
        timing = re.sub(r"\s+", " ", match.group("timing").upper())
        event = re.sub(r"\s+", " ", match.group("event").upper())
        body = sql[match.end() :]
        begin = body.upper().find("BEGIN")
        if begin >= 0:
            statement = body[begin + len("BEGIN") :].strip()
            # Drop the trigger-closing END and any trailing semicolons or
            # whitespace; nested BEGIN...END blocks inside the body keep
            # their inner ENDs. Single char class: no backtracking (S8786).
            statement = re.sub(r"\bEND[;\s]*$", "", statement, flags=re.IGNORECASE).strip()
    return timing, event, statement


def _sqlite_triggers(instance_type: str, table: str, engine):
    del instance_type
    raw = _fetch(
        engine,
        "select name, sql from sqlite_master "
        "where type = 'trigger' and tbl_name = :table_name order by name",
        {"table_name": table},
    )
    return [
        (name, event, timing, statement)
        for name, sql in raw
        if sql is not None
        for timing, event, statement in [_sqlite_trigger_parts(sql)]
    ]


_FETCHERS = {
    "indexes": {
        "mysql": _mysql_indexes,
        "postgresql": _postgres_indexes,
        "sqlite": _sqlite_indexes,
    },
    "constraints": {
        "mysql": _mysql_constraints,
        "postgresql": _postgres_constraints,
        "sqlite": _sqlite_constraints,
    },
    "triggers": {
        "mysql": _relational_triggers,
        "postgresql": _relational_triggers,
        "sqlite": _sqlite_triggers,
    },
}


def _schema_of(instance) -> str:
    """Schema for postgres metadata queries (#135): the validated shared
    pg_schema value or 'public'"""
    schema = validated_pg_schema(getattr(instance.credentials, "schema", ""))
    return schema or "public"


def _fetch_kind_rows(instance, kind: str, table: str) -> list[tuple]:
    """Normalizes one side's schema objects to the fixed kind column set."""
    engine = instance.engine
    if engine is None or kind not in _FETCHERS:
        return []
    dialect = getattr(getattr(engine, "dialect", None), "name", "mysql")
    fetcher: Callable[..., list[tuple]] = _FETCHERS[kind][dialect]
    if dialect == "postgresql":
        return fetcher(instance.credentials.base, table, engine, _schema_of(instance))
    return fetcher(instance.credentials.base, table, engine)


class SchemaDiffResult:  # pylint: disable=too-few-public-methods
    """Per-table schema comparison result across kinds.

    kinds maps the kind name ('columns' plus enabled object kinds) to the
    usual (column names, difference rows) tuple. A value holder is all the
    report writer needs; total_rows is its only consumer-facing helper."""

    def __init__(self, kinds: dict):
        self.kinds: dict = kinds

    def total_rows(self) -> int:
        """Total number of difference rows over all compared kinds."""
        return sum(len(rows) for _names, rows in self.kinds.values())


def get_schema_objects_diff(prod_instance, test_instance, table: str, kind: str, logger):
    """Compare one schema object kind for a table, return (column names, diff rows)."""
    validate_identifier(table)
    prod_rows = _fetch_kind_rows(prod_instance, kind, table)
    test_rows = _fetch_kind_rows(test_instance, kind, table)
    diff_rows = sorted(set(map(tuple, prod_rows)) ^ set(map(tuple, test_rows)), key=_row_sort_key)
    if diff_rows:
        logger.warning("Schema objects of kind %s differ for table %s", kind, table)
    return KIND_COLUMNS[kind], diff_rows


# --- views (database level, not per table) ----------------------------------


def _relational_views(instance_type: str, engine, schema: str = "public"):
    dialect = getattr(getattr(engine, "dialect", None), "name", "")
    if dialect == "postgresql":
        where = "where table_catalog = :table_catalog and table_schema = :pg_schema"
        params = {"table_catalog": instance_type, "pg_schema": schema}
    else:
        where = "where table_schema = :table_schema"
        params = {"table_schema": instance_type}
    query = (
        "select table_name, view_definition from information_schema.views "
        f"{where} order by table_name"
    )
    return _fetch(engine, query, params)


def _sqlite_views(_instance_type: str, engine):
    return _fetch(
        engine,
        "select name, sql from sqlite_master where type = 'view' order by name",
    )


def get_views_diff(prod_instance, test_instance, logger) -> tuple[list, list]:
    """Compare views of the whole database, return (column names, diff rows)."""
    columns = VIEW_COLUMNS

    def rows_of(instance):
        engine = instance.engine
        if engine is None:
            return []
        dialect = getattr(getattr(engine, "dialect", None), "name", "")
        if dialect == "sqlite":
            return _sqlite_views(instance.credentials.base, engine)
        return _relational_views(instance.credentials.base, engine, _schema_of(instance))

    diff_rows = sorted(
        set(map(tuple, rows_of(prod_instance))) ^ set(map(tuple, rows_of(test_instance))),
        key=_row_sort_key,
    )
    if diff_rows:
        logger.warning("Views differ between the compared databases")
    return columns, diff_rows
