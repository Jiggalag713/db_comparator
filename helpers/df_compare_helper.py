"""Comparison helpers: schema diff via SQLAlchemy, data diff via DuckDB."""

import logging
import math
import re
import time
from collections.abc import Callable
from dataclasses import dataclass
from urllib.parse import quote

import duckdb
from sqlalchemy import text

from helpers.credentials import expand_password, sanitize_message
from helpers.sql_helper import (
    connect_timeout_value,
    credential_options,
    normalize_engine,
    validated_pg_schema,
)

IDENTIFIER_PATTERN = r"^[^\x00\r\n`]+$"

PROD_REF = "prod_ref"
TEST_REF = "test_ref"

ATTACH_TYPES = {"mysql": "mysql", "postgres": "postgres", "sqlite": "sqlite"}

CHANGE_MISSING_IN_TEST = "missing in test"
CHANGE_MISSING_IN_PROD = "missing in prod"
CHANGE_UPDATED = "updated"

# Checksum mode (issue #131): the more rows a table has, the more hash
# buckets the checksum pass splits it into; a full comparison then runs
# only over the buckets that differ.
BUCKET_MIN = 4
BUCKET_MAX = 64
ROWS_PER_BUCKET = 250_000


def validate_identifier(identifier: str) -> str:
    """Return the identifier if it contains no SQL-breaking characters, raise otherwise.

    Identifiers are later double-quoted in queries, so any printable name
    (spaces, hyphens, unicode) is allowed; backtick, NUL and line breaks are not."""
    if re.fullmatch(IDENTIFIER_PATTERN, identifier):
        return identifier
    raise ValueError(f"Unsafe SQL identifier: {identifier!r}")


def _quote_identifier(identifier: str) -> str:
    """Double-quote an identifier for use inside a DuckDB query."""
    return '"' + identifier.replace('"', '""') + '"'


def _quote_libpq(value: object) -> str:
    """Quote a value for a libpq conninfo string."""
    return "'" + str(value).replace("\\", "\\\\").replace("'", "\\'") + "'"


def _sql_string(value: str) -> str:
    """Quote a value as a SQL string literal (doubles inner single quotes)."""
    return "'" + value.replace("'", "''") + "'"


def _mysql_tls_query(credentials) -> str:
    """Renders optional mysql URI TLS attributes (issue #127).

    The duckdb mysql extension parses ?ssl-mode/&ssl-ca URI attributes;
    percent-encoding keeps reserved characters safe. Providing ssl_ca
    turns on server certificate verification (verify_ca). The extension
    has no connect-timeout URI attribute, so connect_timeout does not
    apply to the mysql ATTACH string."""
    options = credential_options(credentials)
    tls_options = []
    if options.ssl_ca:
        tls_options.append("ssl-mode=verify_ca")
        tls_options.append("ssl-ca=" + quote(str(options.ssl_ca), safe=""))
    return ("?" + "&".join(tls_options)) if tls_options else ""


def _postgres_tls_conninfo(credentials) -> str:
    """Renders optional libpq TLS parameters (issue #127)"""
    parts = []
    options = credential_options(credentials)
    if options.sslmode:
        parts.append(f"sslmode={_quote_libpq(options.sslmode)}")
    if options.sslrootcert:
        parts.append(f"sslrootcert={_quote_libpq(options.sslrootcert)}")
    timeout = connect_timeout_value(credentials)
    if timeout is not None:
        parts.append(f"connect_timeout={_quote_libpq(timeout)}")
    return (" " + " ".join(parts)) if parts else ""


def attach_string(credentials) -> str:
    """Build a DuckDB ATTACH connection string for the credentials dialect."""
    engine = normalize_engine(getattr(credentials, "engine", "mysql"))
    if engine == "mysql":
        user = quote(str(credentials.user), safe="")
        password = quote(str(expand_password(credentials.password)), safe="")
        base = quote(str(credentials.base), safe="")
        return (
            f"mysql://{user}:{password}@{credentials.host}:{credentials.port}/{base}"
            + _mysql_tls_query(credentials)
        )
    if engine == "postgres":
        return (
            f"host={_quote_libpq(credentials.host)} port={_quote_libpq(credentials.port)} "
            f"user={_quote_libpq(credentials.user)} "
            f"password={_quote_libpq(expand_password(credentials.password))} "
            f"dbname={_quote_libpq(credentials.base)}" + _postgres_tls_conninfo(credentials)
        )
    if engine == "sqlite":
        # DuckDB's sqlite extension ATTACHes the raw file path; single quotes
        # are escaped later by the caller wrapping the string in SQL literals.
        return str(credentials.base)
    raise ValueError(f"Unsupported engine: {engine!r}, supported: {sorted(ATTACH_TYPES)}")


def _diff_schema(credentials) -> str:
    """Schema qualifier for an attached database in duckdb queries (#135).

    postgres: the shared pg_schema value or 'public' (three-part names,
    duckdb does not resolve unqualified names via the pg search_path);
    mysql/sqlite: '' — two-part names as before."""
    if normalize_engine(getattr(credentials, "engine", "mysql")) != "postgres":
        return ""
    schema = validated_pg_schema(credential_options(credentials).schema)
    return schema or "public"


def _table_ref(ref: str, schema: str, table: str) -> str:
    """Renders a (three-part for postgres, two-part otherwise) attached
    database reference (issue #135)"""
    if schema:
        return f"{ref}.{_quote_identifier(schema)}.{_quote_identifier(table)}"
    return f"{ref}.{_quote_identifier(table)}"


def build_diff_query(
    table: str,
    columns: list[str],
    condition_of: Callable[[str | None], str] | None = None,
    schema: str = "",
) -> str:
    """Build the symmetric difference query between prod and test tables.

    EXCEPT ALL keeps duplicate multiplicity, so rows present a different
    number of times on each side are reported. An optional condition
    builder (issue #131 watermark filter) restricts rows on both sides;
    it receives None as the alias because these branches have none.
    schema qualifies the table for attached postgres databases (#135)."""
    selected = ", ".join(_quote_identifier(column) for column in columns)
    prod_table = _table_ref(PROD_REF, schema, table)
    test_table = _table_ref(TEST_REF, schema, table)
    condition = condition_of(None) if condition_of else None
    where = f" WHERE {condition}" if condition else ""
    return (
        f"(SELECT {selected} FROM {prod_table}{where} "
        f"EXCEPT ALL SELECT {selected} FROM {test_table}{where}) "
        f"UNION ALL "
        f"(SELECT {selected} FROM {test_table}{where} "
        f"EXCEPT ALL SELECT {selected} FROM {prod_table}{where})"
    )


def compute_diff(connection, table: str, columns: list[str], schema: str = "") -> list[tuple]:
    """Execute the diff query on an already attached DuckDB connection."""
    validate_identifier(table)
    for column in columns:
        validate_identifier(column)
    rows = connection.execute(build_diff_query(table, columns, schema=schema)).fetchall()
    return list(rows)


class ComparisonCancelled(RuntimeError):
    """Raised when the user requested cancellation mid-comparison (issue #107)."""


@dataclass
class DiffRun:
    """Target of one data diff: both credential sides plus the table
    identity (columns, key columns) and the logger for progress messages."""

    prod_credentials: object
    test_credentials: object
    table: str
    columns: list
    key_columns: list
    logger: logging.Logger


@dataclass
class RunLimits:
    """Optional batch streaming settings shared by the diff entry points:
    fetch batch size, per-table timeout in seconds and the cancellation
    probe (issues #107, #132)."""

    batch_size: object = None
    timeout_seconds: object = None
    is_cancelled: Callable | None = None


def _changed_values_condition(columns: list[str], key_columns: list[str]) -> str:
    """IS DISTINCT FROM disjunction over the non-key columns; rows matched
    by keys where it is true are reported as 'updated'."""
    non_key_columns = [column for column in columns if column not in key_columns]
    if not non_key_columns:
        return ""
    return " OR ".join(
        f"p.{_quote_identifier(column)} IS DISTINCT FROM t.{_quote_identifier(column)}"
        for column in non_key_columns
    )


def build_pk_diff_query(
    table: str,
    columns: list[str],
    key_columns: list[str],
    condition_of: Callable[[str | None], str] | None = None,
    schema: str = "",
) -> str:
    """Build the classified diff query for tables compared by key columns.

    Returns one row per difference prefixed with its change type:
    'missing in test' (present only in prod), 'missing in prod' (present
    only in test) or 'updated' (present in both, non-key columns differ).
    IS NOT DISTINCT FROM keeps NULL keys and NULL values comparable;
    duplicate key values fan out matched pairs, so keys are expected to
    be unique. An optional condition builder (issue #131 watermark filter
    or checksum bucket restriction) restricts the scanned rows of every
    branch; it receives the branch alias ('p' or 't') so the condition
    can qualify column names unambiguously."""
    keys_join = " AND ".join(
        f"p.{_quote_identifier(key)} IS NOT DISTINCT FROM t.{_quote_identifier(key)}"
        for key in key_columns
    )
    prod_table = _table_ref(PROD_REF, schema, table)
    test_table = _table_ref(TEST_REF, schema, table)
    prod_selected = ", ".join(f"p.{_quote_identifier(column)}" for column in columns)
    test_selected = ", ".join(f"t.{_quote_identifier(column)}" for column in columns)

    def branch_condition(alias: str) -> str:
        """Renders the condition prefix of one branch"""
        return f" {condition_of(alias)} AND" if condition_of else ""

    missing_in_test = (
        f"SELECT {_sql_string(CHANGE_MISSING_IN_TEST)} AS change, {prod_selected} "
        f"FROM {prod_table} p "
        f"WHERE{branch_condition('p')} NOT EXISTS "
        f"(SELECT 1 FROM {test_table} t WHERE {keys_join})"
    )
    missing_in_prod = (
        f"SELECT {_sql_string(CHANGE_MISSING_IN_PROD)} AS change, {test_selected} "
        f"FROM {test_table} t "
        f"WHERE{branch_condition('t')} NOT EXISTS "
        f"(SELECT 1 FROM {prod_table} p WHERE {keys_join})"
    )
    branches = [missing_in_test, missing_in_prod]
    differ = _changed_values_condition(columns, key_columns)
    if differ:
        branches.append(
            f"SELECT {_sql_string(CHANGE_UPDATED)} AS change, {prod_selected} "
            f"FROM {prod_table} p JOIN {test_table} t ON {keys_join} "
            f"WHERE{branch_condition('p')} {differ}"
        )
    return " UNION ALL ".join(f"({branch})" for branch in branches)


def compute_pk_diff(
    connection, table: str, columns: list[str], key_columns: list[str]
) -> list[tuple]:
    """Execute the classified diff query on an already attached connection."""
    validate_identifier(table)
    for column in columns:
        validate_identifier(column)
    for key in key_columns:
        validate_identifier(key)
    rows = connection.execute(build_pk_diff_query(table, columns, key_columns)).fetchall()
    return list(rows)


def _attach_databases(prod_credentials, test_credentials):
    """Normalize engines, open a DuckDB connection and ATTACH both databases.

    Raises ValueError for unsupported engines. Returns the open connection;
    the caller is responsible for closing it."""
    prod_engine = normalize_engine(getattr(prod_credentials, "engine", "mysql"))
    test_engine = normalize_engine(getattr(test_credentials, "engine", "mysql"))
    if prod_engine not in ATTACH_TYPES or test_engine not in ATTACH_TYPES:
        raise ValueError(
            f"Unsupported engine: {prod_engine!r}/{test_engine!r}, "
            f"supported: {sorted(ATTACH_TYPES)}"
        )
    connection = duckdb.connect()
    try:
        # READ_ONLY blocks writes at the extension level: the comparator only
        # ever reads, and must not be able to touch the source databases.
        connection.execute(
            f"ATTACH {_sql_string(attach_string(prod_credentials))} AS {PROD_REF} "
            f"(TYPE {ATTACH_TYPES[prod_engine]}, READ_ONLY)"
        )
        connection.execute(
            f"ATTACH {_sql_string(attach_string(test_credentials))} AS {TEST_REF} "
            f"(TYPE {ATTACH_TYPES[test_engine]}, READ_ONLY)"
        )
    except Exception as error:
        connection.close()
        error.args = (
            sanitize_message(
                str(error),
                (
                    expand_password(getattr(prod_credentials, "password", "")),
                    expand_password(getattr(test_credentials, "password", "")),
                ),
            ),
        )
        raise
    return connection


def _skip_on_missing_columns(connection, table: str, columns: list[str], logger, schema="") -> bool:
    """Warn and report True when requested columns are absent from the test table.

    EXCEPT requires identical column sets on both sides; tables whose
    schemas drifted are covered by the schema report instead."""
    missing = missing_test_columns(connection, table, columns, schema)
    if missing:
        logger.warning(
            "Columns %s do not exist in the test table %s, "
            "data comparison is skipped, see the schema report...",
            ", ".join(missing),
            table,
        )
    return bool(missing)


def _fetch_pk_rows(cursor, table: str, limits: RunLimits) -> list[tuple]:
    """Streams classified diff rows honoring cancellation and deadline.

    Raises ComparisonCancelled when limits.is_cancelled() turns True and
    TimeoutError when the deadline (derived from limits.timeout_seconds)
    passes (checks happen between batches)."""
    deadline = _deadline_from_timeout(limits.timeout_seconds)
    rows: list[tuple] = []
    while True:
        if limits.is_cancelled is not None and limits.is_cancelled():
            raise ComparisonCancelled(f"data comparison of table {table} cancelled by user")
        if deadline is not None and time.monotonic() > deadline:
            raise TimeoutError(
                f"data comparison of table {table} exceeded {limits.timeout_seconds} seconds"
            )
        batch = cursor.fetchmany(limits.batch_size) if limits.batch_size else cursor.fetchall()
        if not batch:
            break
        rows.extend(batch)
        if not limits.batch_size:
            break
    return rows


def _deadline_from_timeout(timeout_seconds) -> float | None:
    """Converts a config timeout into a monotonic deadline; invalid or
    non-positive values disable the deadline (checked between batches)."""
    try:
        timeout_value = float(timeout_seconds) if timeout_seconds else 0
    except (TypeError, ValueError):
        timeout_value = 0
    return time.monotonic() + timeout_value if timeout_value > 0 else None


def get_pk_tables_diff(run: DiffRun, limits: RunLimits | None = None) -> list[tuple]:
    """Compare table rows by key columns and return classified diff rows.

    Same attach/skip semantics as get_tables_diff. With limits.batch_size the
    result is streamed via fetchmany and limits.timeout_seconds (checked between
    batches, non-positive values disable the deadline) or cancellation
    (limits.is_cancelled callable) abort the comparison with TimeoutError /
    ComparisonCancelled; without batch_size everything
    is fetched at once and the checks degenerate to a pre-fetch test."""
    settings = limits if limits is not None else RunLimits()
    validate_identifier(run.table)
    for column in run.columns:
        validate_identifier(column)
    for key in run.key_columns:
        validate_identifier(key)
    run.logger.debug("DuckDB key-based data diff for table %s", run.table)
    connection = _attach_databases(run.prod_credentials, run.test_credentials)
    schema = _diff_schema(run.prod_credentials)
    try:
        if _skip_on_missing_columns(connection, run.table, run.columns, run.logger, schema):
            return []
        cursor = connection.execute(
            build_pk_diff_query(run.table, run.columns, run.key_columns, schema=schema)
        )
        return _fetch_pk_rows(cursor, run.table, settings)
    finally:
        connection.close()


def _watermark_literal(value) -> str:
    """Renders a stored watermark mark as an SQL literal (issue #131).

    Numbers are rendered as-is; everything else is quoted as an SQL string.
    Date/time marks are stored as their string representation by
    incremental_helper.update_mark, so the quoted literal still compares
    correctly against timestamp columns."""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return str(value)
    return _sql_string(str(value))


def watermark_condition(wm_column: str, stored_mark):
    """Builds the watermark filter applied to both sides of a diff (#131).

    Returns a condition builder receiving the branch alias so column
    names stay unambiguous inside JOIN branches."""
    validate_identifier(wm_column)
    quoted = _quote_identifier(wm_column)
    literal = _watermark_literal(stored_mark)

    def condition(alias: str | None) -> str:
        prefix = f"{alias}." if alias else ""
        return f"{prefix}{quoted} > {literal}"

    return condition


def bucket_condition(key_columns: list[str], ranges: int, buckets: list[int]):
    """Builds the hash-bucket restriction for the checksum mode (#131).

    Returns a condition builder receiving the branch alias, same contract
    as watermark_condition."""
    keys = ", ".join(_quote_identifier(key) for key in key_columns)
    selected = ", ".join(str(int(bucket)) for bucket in buckets)

    def condition(alias: str | None) -> str:
        prefix = f"{alias}." if alias else ""
        return f"(hash({prefix}{keys}) % {int(ranges)}) IN ({selected})"

    return condition


def checksum_ranges(row_count: int) -> int:
    """Splits row_count rows into 4..64 checksum buckets (#131)"""
    needed = math.ceil(row_count / ROWS_PER_BUCKET)
    return min(BUCKET_MAX, max(BUCKET_MIN, needed))


def get_differing_buckets(run: DiffRun) -> tuple[list[int], int]:
    """Checksum pass of the incremental mode (#131).

    Computes per-bucket row counts and hash sums for both sides inside one
    DuckDB connection and returns the bucket numbers whose aggregates
    differ, together with the bucket count that was used. An empty result
    means both sides are byte-equal per bucket, so a full comparison can
    be skipped entirely."""
    validate_identifier(run.table)
    for column in run.columns:
        validate_identifier(column)
    for key in run.key_columns:
        validate_identifier(key)
    run.logger.debug("DuckDB checksum pass for table %s", run.table)
    connection = _attach_databases(run.prod_credentials, run.test_credentials)
    schema = _diff_schema(run.prod_credentials)
    try:
        if _skip_on_missing_columns(connection, run.table, run.columns, run.logger, schema=schema):
            return [], 0
        row_count = connection.execute(
            f"SELECT count(*) FROM {_table_ref(PROD_REF, schema, run.table)}"
        ).fetchone()
        ranges = checksum_ranges(int(row_count[0]) if row_count else 0)
        hashed_keys = ", ".join(_quote_identifier(key) for key in run.key_columns)
        hashed_columns = ", ".join(_quote_identifier(column) for column in run.columns)
        aggregate = (
            "SELECT (hash({keys}) % {ranges}) AS bucket, count(*) AS cnt, "
            "sum(hash({cols})) AS chk FROM {table} GROUP BY 1"
        )
        prod_side = aggregate.format(
            keys=hashed_keys,
            ranges=ranges,
            cols=hashed_columns,
            table=_table_ref(PROD_REF, schema, run.table),
        )
        test_side = aggregate.format(
            keys=hashed_keys,
            ranges=ranges,
            cols=hashed_columns,
            table=_table_ref(TEST_REF, schema, run.table),
        )
        buckets = connection.execute(
            f"WITH p AS ({prod_side}), t AS ({test_side}) "
            "SELECT coalesce(p.bucket, t.bucket) FROM p "
            "FULL OUTER JOIN t ON p.bucket = t.bucket "
            "WHERE p.cnt IS DISTINCT FROM t.cnt OR p.chk IS DISTINCT FROM t.chk"
        ).fetchall()
        return [int(bucket[0]) for bucket in buckets], ranges
    finally:
        connection.close()


def get_incremental_diff(
    run: DiffRun,
    wm_column: str,
    stored_mark,
    limits: RunLimits | None = None,
) -> tuple[list[tuple], object]:
    """Watermark pass of the incremental mode (#131).

    Runs the regular diff (classified when key columns are configured,
    plain EXCEPT ALL otherwise) restricted to rows with
    wm_column > stored_mark on both sides, and returns the diff rows
    together with the fresh watermark (max of the watermark column in
    prod) to store for the next run. Accuracy trade-off, documented in
    the README: only the rows inside the watermark window are visible,
    so UPDATEs/DELETEs of older rows are missed while the mark does not
    move backwards."""
    settings = limits if limits is not None else RunLimits()
    validate_identifier(run.table)
    for column in run.columns:
        validate_identifier(column)
    for key in run.key_columns:
        validate_identifier(key)
    validate_identifier(wm_column)
    run.logger.debug("DuckDB watermark data diff for table %s", run.table)
    condition_of = watermark_condition(wm_column, stored_mark)
    connection = _attach_databases(run.prod_credentials, run.test_credentials)
    schema = _diff_schema(run.prod_credentials)
    try:
        if _skip_on_missing_columns(connection, run.table, run.columns, run.logger, schema=schema):
            return [], stored_mark
        if run.key_columns:
            query = build_pk_diff_query(
                run.table, run.columns, run.key_columns, condition_of, schema=schema
            )
        else:
            query = build_diff_query(run.table, run.columns, condition_of, schema=schema)
        cursor = connection.execute(query)
        rows = _fetch_pk_rows(cursor, run.table, settings)
        mark_row = connection.execute(
            f"SELECT max({_quote_identifier(wm_column)}) "
            f"FROM {_table_ref(PROD_REF, schema, run.table)}"
        ).fetchone()
        new_mark = mark_row[0] if mark_row else None
        return rows, new_mark
    finally:
        connection.close()


def get_bucket_diff(
    run: DiffRun,
    ranges: int,
    buckets: list[int],
    limits: RunLimits | None = None,
) -> list[tuple]:
    """Full classified comparison restricted to the differing checksum
    buckets of the incremental mode (#131)."""
    settings = limits if limits is not None else RunLimits()
    validate_identifier(run.table)
    for column in run.columns:
        validate_identifier(column)
    for key in run.key_columns:
        validate_identifier(key)
    run.logger.debug("DuckDB bucket-restricted data diff for table %s", run.table)
    condition_of = bucket_condition(run.key_columns, ranges, buckets)
    connection = _attach_databases(run.prod_credentials, run.test_credentials)
    schema = _diff_schema(run.prod_credentials)
    try:
        if _skip_on_missing_columns(connection, run.table, run.columns, run.logger, schema=schema):
            return []
        cursor = connection.execute(
            build_pk_diff_query(
                run.table, run.columns, run.key_columns, condition_of, schema=schema
            )
        )
        return _fetch_pk_rows(cursor, run.table, settings)
    finally:
        connection.close()


def max_watermark(credentials, table: str, wm_column: str):
    """Returns the current max of the watermark column in prod (#131).

    Used to advance the stored mark after non-watermark comparisons.
    Errors are sanitized exactly like the diff attach errors, so
    connection strings never leak into logs."""
    validate_identifier(table)
    validate_identifier(wm_column)
    engine = normalize_engine(getattr(credentials, "engine", "mysql"))
    if engine not in ATTACH_TYPES:
        raise ValueError(f"Unsupported engine: {engine!r}, supported: {sorted(ATTACH_TYPES)}")
    connection = duckdb.connect()
    try:
        connection.execute(
            f"ATTACH {_sql_string(attach_string(credentials))} AS {PROD_REF} "
            f"(TYPE {ATTACH_TYPES[engine]}, READ_ONLY)"
        )
    except Exception as error:
        connection.close()
        error.args = (
            sanitize_message(str(error), (expand_password(getattr(credentials, "password", "")),)),
        )
        raise
    try:
        row = connection.execute(
            f"SELECT max({_quote_identifier(wm_column)}) "
            f"FROM {_table_ref(PROD_REF, _diff_schema(credentials), table)}"
        ).fetchone()
        return row[0] if row else None
    finally:
        connection.close()


def missing_test_columns(connection, table: str, columns: list[str], schema: str = "") -> list[str]:
    """Returns requested columns absent from the attached test table."""
    actual = {
        str(row[0]).lower()
        for row in connection.execute(f"DESCRIBE {_table_ref(TEST_REF, schema, table)}").fetchall()
    }
    return [column for column in columns if str(column).lower() not in actual]


def get_tables_diff(
    prod_credentials, test_credentials, table: str, columns: list[str], logger
) -> list[tuple]:
    """Compare table rows between two attached databases and return diff rows.

    Raises on any failure (unsupported engine, connection/extension error,
    invalid identifiers or missing table) so callers never mistake a failed
    comparison for an empty difference. Requested columns missing from the
    test table (schema drift) produce an empty result with a warning instead
    of a query error."""
    logger.debug("DuckDB data diff for table %s", table)
    connection = _attach_databases(prod_credentials, test_credentials)
    schema = _diff_schema(prod_credentials)
    try:
        if _skip_on_missing_columns(connection, table, columns, logger, schema):
            return []
        return compute_diff(connection, table, columns, schema)
    finally:
        connection.close()


SQLITE_SCHEMA_VALUES = {
    "COLUMN_NAME": 1,
    "ORDINAL_POSITION": 0,
    "COLUMN_DEFAULT": 4,
    "IS_NULLABLE": 3,
    "DATA_TYPE": 2,
}


def _sqlite_schema_rows(table: str, engine, columns: list[str]):
    """Fetch sqlite column metadata via PRAGMA table_info (no information_schema)."""
    quoted_table = '"' + table.replace('"', '""') + '"'
    with engine.connect() as connection:
        pragma_rows = connection.execute(text(f"pragma table_info({quoted_table})")).fetchall()
    if pragma_rows:
        mapped = [
            {
                name: (
                    ("YES" if not row[3] else "NO")
                    if name == "IS_NULLABLE"
                    else (row[index] + 1 if name == "ORDINAL_POSITION" else row[index])
                )
                for name, index in SQLITE_SCHEMA_VALUES.items()
            }
            for row in pragma_rows
        ]
    else:
        mapped = []
    names = list(columns)
    rows = [tuple(values.get(column) for column in columns) for values in mapped]
    return names, rows


def get_table_schema_dataframe(
    instance_type: str, table: str, engine, columns: list[str], schema: str = "public"
):
    """Fetch column metadata rows for one table, return (column names, rows).

    schema is the information_schema.table_schema of the table (#135):
    the shared pg_schema value or 'public' for postgres; mysql ignores it
    (its table_schema is the database name)."""
    if engine is None:
        return [], []
    validate_identifier(table)
    for column in columns:
        validate_identifier(column)
    dialect = getattr(getattr(engine, "dialect", None), "name", "")
    if dialect == "sqlite":
        return _sqlite_schema_rows(table, engine, columns)
    selected = ", ".join(column for column in columns)
    if dialect == "postgresql":
        where = (
            "where table_catalog=:table_catalog and table_schema=:pg_schema "
            "and table_name=:table_name;"
        )
        params = {
            "table_catalog": instance_type,
            "pg_schema": schema,
            "table_name": table,
        }
    else:
        where = "where table_schema=:table_schema and table_name=:table_name;"
        params = {"table_schema": instance_type, "table_name": table}
    query = text("select " + selected + " from information_schema.columns " + where)
    with engine.connect() as connection:
        result = connection.execute(query, params)
        rows = list(result.fetchall())
        names = list(result.keys())
    return names, rows


def _row_sort_key(row: tuple) -> tuple:
    """None-safe, type-safe sort key for metadata row tuples."""
    return tuple((value is None, "" if value is None else str(value)) for value in row)


IDENTITY_SCHEMA_COLUMNS = {"table_catalog", "table_name"}


def diffable_columns(columns: list[str]) -> list[str]:
    """Drops catalog/table-name columns: they differ per database by design (E6)."""
    return [column for column in columns if str(column).lower() not in IDENTITY_SCHEMA_COLUMNS]


def get_schema_diff(prod_instance, test_instance, table: str, columns: list[str], logger):
    """Compare table metadata between prod and test, return (column names, diff rows)."""
    columns = diffable_columns(columns)
    prod_names, prod_rows = get_table_schema_dataframe(
        prod_instance.credentials.base,
        table,
        prod_instance.engine,
        columns,
        getattr(prod_instance.credentials, "schema", "") or "public",
    )
    test_names, test_rows = get_table_schema_dataframe(
        test_instance.credentials.base,
        table,
        test_instance.engine,
        columns,
        getattr(test_instance.credentials, "schema", "") or "public",
    )
    if len(prod_names) != len(test_names):
        logger.warning("Schema column lists differ for table %s", table)
    diff_rows = sorted(set(map(tuple, prod_rows)) ^ set(map(tuple, test_rows)), key=_row_sort_key)
    return prod_names, diff_rows
