"""Comparison helpers: schema diff via SQLAlchemy, data diff via DuckDB."""

import re
import time
from urllib.parse import quote

import duckdb
from sqlalchemy import text

from helpers.credentials import expand_password, sanitize_message
from helpers.sql_helper import connect_timeout_value, normalize_engine

IDENTIFIER_PATTERN = r"^[^\x00\r\n`]+$"

PROD_REF = "prod_ref"
TEST_REF = "test_ref"

ATTACH_TYPES = {"mysql": "mysql", "postgres": "postgres", "sqlite": "sqlite"}

CHANGE_MISSING_IN_TEST = "missing in test"
CHANGE_MISSING_IN_PROD = "missing in prod"
CHANGE_UPDATED = "updated"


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
    options = []
    if getattr(credentials, "ssl_ca", ""):
        options.append("ssl-mode=verify_ca")
        options.append("ssl-ca=" + quote(str(credentials.ssl_ca), safe=""))
    return ("?" + "&".join(options)) if options else ""


def _postgres_tls_conninfo(credentials) -> str:
    """Renders optional libpq TLS parameters (issue #127)"""
    parts = []
    if getattr(credentials, "sslmode", ""):
        parts.append(f"sslmode={_quote_libpq(credentials.sslmode)}")
    if getattr(credentials, "sslrootcert", ""):
        parts.append(f"sslrootcert={_quote_libpq(credentials.sslrootcert)}")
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


def build_diff_query(table: str, columns: list[str]) -> str:
    """Build the symmetric difference query between prod and test tables.

    EXCEPT ALL keeps duplicate multiplicity, so rows present a different
    number of times on each side are reported."""
    selected = ", ".join(_quote_identifier(column) for column in columns)
    prod_table = f"{PROD_REF}.{_quote_identifier(table)}"
    test_table = f"{TEST_REF}.{_quote_identifier(table)}"
    return (
        f"(SELECT {selected} FROM {prod_table} "
        f"EXCEPT ALL SELECT {selected} FROM {test_table}) "
        f"UNION ALL "
        f"(SELECT {selected} FROM {test_table} "
        f"EXCEPT ALL SELECT {selected} FROM {prod_table})"
    )


def compute_diff(connection, table: str, columns: list[str]) -> list[tuple]:
    """Execute the diff query on an already attached DuckDB connection."""
    validate_identifier(table)
    for column in columns:
        validate_identifier(column)
    rows = connection.execute(build_diff_query(table, columns)).fetchall()
    return list(rows)


class ComparisonCancelled(RuntimeError):
    """Raised when the user requested cancellation mid-comparison (issue #107)."""


def build_pk_diff_query(table: str, columns: list[str], key_columns: list[str]) -> str:
    """Build the classified diff query for tables compared by key columns.

    Returns one row per difference prefixed with its change type:
    'missing in test' (present only in prod), 'missing in prod' (present
    only in test) or 'updated' (present in both, non-key columns differ).
    IS NOT DISTINCT FROM keeps NULL keys and NULL values comparable;
    duplicate key values fan out matched pairs, so keys are expected to
    be unique."""
    keys_join = " AND ".join(
        f"p.{_quote_identifier(key)} IS NOT DISTINCT FROM t.{_quote_identifier(key)}"
        for key in key_columns
    )
    prod_table = f"{PROD_REF}.{_quote_identifier(table)}"
    test_table = f"{TEST_REF}.{_quote_identifier(table)}"
    prod_selected = ", ".join(f"p.{_quote_identifier(column)}" for column in columns)
    test_selected = ", ".join(f"t.{_quote_identifier(column)}" for column in columns)
    missing_in_test = (
        f"SELECT {_sql_string(CHANGE_MISSING_IN_TEST)} AS change, {prod_selected} "
        f"FROM {prod_table} p "
        f"WHERE NOT EXISTS (SELECT 1 FROM {test_table} t WHERE {keys_join})"
    )
    missing_in_prod = (
        f"SELECT {_sql_string(CHANGE_MISSING_IN_PROD)} AS change, {test_selected} "
        f"FROM {test_table} t "
        f"WHERE NOT EXISTS (SELECT 1 FROM {prod_table} p WHERE {keys_join})"
    )
    branches = [missing_in_test, missing_in_prod]
    non_key_columns = [column for column in columns if column not in key_columns]
    if non_key_columns:
        differ = " OR ".join(
            f"p.{_quote_identifier(column)} IS DISTINCT FROM t.{_quote_identifier(column)}"
            for column in non_key_columns
        )
        branches.append(
            f"SELECT {_sql_string(CHANGE_UPDATED)} AS change, {prod_selected} "
            f"FROM {prod_table} p JOIN {test_table} t ON {keys_join} WHERE {differ}"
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


def _skip_on_missing_columns(connection, table: str, columns: list[str], logger) -> bool:
    """Warn and report True when requested columns are absent from the test table.

    EXCEPT requires identical column sets on both sides; tables whose
    schemas drifted are covered by the schema report instead."""
    missing = missing_test_columns(connection, table, columns)
    if missing:
        logger.warning(
            "Columns %s do not exist in the test table %s, "
            "data comparison is skipped, see the schema report...",
            ", ".join(missing),
            table,
        )
    return bool(missing)


def _fetch_pk_rows(cursor, table, batch_size, deadline, timeout_seconds, is_cancelled):
    """Streams classified diff rows honoring cancellation and deadline.

    Raises ComparisonCancelled when is_cancelled() turns True and
    TimeoutError when the deadline passes (checks happen between batches)."""
    # pylint: disable=too-many-arguments,too-many-positional-arguments
    rows: list[tuple] = []
    while True:
        if is_cancelled is not None and is_cancelled():
            raise ComparisonCancelled(f"data comparison of table {table} cancelled by user")
        if deadline is not None and time.monotonic() > deadline:
            raise TimeoutError(
                f"data comparison of table {table} exceeded {timeout_seconds} seconds"
            )
        batch = cursor.fetchmany(batch_size) if batch_size else cursor.fetchall()
        if not batch:
            break
        rows.extend(batch)
        if not batch_size:
            break
    return rows


def get_pk_tables_diff(
    prod_credentials,
    test_credentials,
    table: str,
    columns: list[str],
    key_columns: list[str],
    logger,
    batch_size=None,
    timeout_seconds=None,
    is_cancelled=None,
) -> list[tuple]:
    """Compare table rows by key columns and return classified diff rows.

    Same attach/skip semantics as get_tables_diff. With batch_size the
    result is streamed via fetchmany and timeout_seconds (checked between
    batches, non-positive values disable the deadline) or cancellation
    (is_cancelled callable) abort the comparison with TimeoutError /
    ComparisonCancelled; without batch_size everything
    is fetched at once and the checks degenerate to a pre-fetch test."""
    # pylint: disable=too-many-arguments,too-many-positional-arguments
    validate_identifier(table)
    for column in columns:
        validate_identifier(column)
    for key in key_columns:
        validate_identifier(key)
    logger.debug("DuckDB key-based data diff for table %s", table)
    connection = _attach_databases(prod_credentials, test_credentials)
    try:
        if _skip_on_missing_columns(connection, table, columns, logger):
            return []
        # table_timeout arrives from the config as a string ('10000');
        # non-numeric or non-positive values simply disable the deadline.
        try:
            timeout_value = float(timeout_seconds) if timeout_seconds else 0
        except (TypeError, ValueError):
            timeout_value = 0
        deadline = time.monotonic() + timeout_value if timeout_value > 0 else None
        cursor = connection.execute(build_pk_diff_query(table, columns, key_columns))
        return _fetch_pk_rows(cursor, table, batch_size, deadline, timeout_seconds, is_cancelled)
    finally:
        connection.close()


def missing_test_columns(connection, table: str, columns: list[str]) -> list[str]:
    """Returns requested columns absent from the attached test table."""
    actual = {
        str(row[0]).lower()
        for row in connection.execute(f"DESCRIBE {TEST_REF}.{_quote_identifier(table)}").fetchall()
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
    try:
        if _skip_on_missing_columns(connection, table, columns, logger):
            return []
        return compute_diff(connection, table, columns)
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


def get_table_schema_dataframe(instance_type: str, table: str, engine, columns: list[str]):
    """Fetch column metadata rows for one table, return (column names, rows)."""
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
            "where table_catalog=:table_schema and table_schema='public' "
            "and table_name=:table_name;"
        )
    else:
        where = "where table_schema=:table_schema and table_name=:table_name;"
    query = text("select " + selected + " from information_schema.columns " + where)
    with engine.connect() as connection:
        result = connection.execute(query, {"table_schema": instance_type, "table_name": table})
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
        prod_instance.credentials.base, table, prod_instance.engine, columns
    )
    test_names, test_rows = get_table_schema_dataframe(
        test_instance.credentials.base, table, test_instance.engine, columns
    )
    if len(prod_names) != len(test_names):
        logger.warning("Schema column lists differ for table %s", table)
    diff_rows = sorted(set(map(tuple, prod_rows)) ^ set(map(tuple, test_rows)), key=_row_sort_key)
    return prod_names, diff_rows
