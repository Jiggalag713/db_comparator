"""Comparison helpers: schema diff via SQLAlchemy, data diff via DuckDB."""

import re
from urllib.parse import quote

import duckdb
from sqlalchemy import text

from helpers.sql_helper import normalize_engine

IDENTIFIER_PATTERN = r"^[^\x00\r\n`]+$"

PROD_REF = "prod_ref"
TEST_REF = "test_ref"

ATTACH_TYPES = {"mysql": "mysql", "postgres": "postgres"}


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


def attach_string(credentials) -> str:
    """Build a DuckDB ATTACH connection string for the credentials dialect."""
    engine = normalize_engine(getattr(credentials, "engine", "mysql"))
    if engine == "mysql":
        user = quote(str(credentials.user), safe="")
        password = quote(str(credentials.password), safe="")
        base = quote(str(credentials.base), safe="")
        return f"mysql://{user}:{password}@{credentials.host}:{credentials.port}/{base}"
    if engine == "postgres":
        return (
            f"host={_quote_libpq(credentials.host)} port={_quote_libpq(credentials.port)} "
            f"user={_quote_libpq(credentials.user)} password={_quote_libpq(credentials.password)} "
            f"dbname={_quote_libpq(credentials.base)}"
        )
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


def missing_test_columns(connection, table: str, columns: list[str]) -> list[str]:
    """Returns requested columns absent from the attached test table.

    EXCEPT requires identical column sets on both sides; tables whose
    schemas drifted are covered by the schema report instead."""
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
    prod_engine = normalize_engine(getattr(prod_credentials, "engine", "mysql"))
    test_engine = normalize_engine(getattr(test_credentials, "engine", "mysql"))
    if prod_engine not in ATTACH_TYPES or test_engine not in ATTACH_TYPES:
        raise ValueError(
            f"Unsupported engine: {prod_engine!r}/{test_engine!r}, "
            f"supported: {sorted(ATTACH_TYPES)}"
        )
    connection = duckdb.connect()
    try:
        connection.execute(
            f"ATTACH {_sql_string(attach_string(prod_credentials))} AS {PROD_REF} "
            f"(TYPE {ATTACH_TYPES[prod_engine]})"
        )
        connection.execute(
            f"ATTACH {_sql_string(attach_string(test_credentials))} AS {TEST_REF} "
            f"(TYPE {ATTACH_TYPES[test_engine]})"
        )
        missing = missing_test_columns(connection, table, columns)
        if missing:
            logger.warning(
                "Columns %s do not exist in the test table %s, "
                "data comparison is skipped, see the schema report...",
                ", ".join(missing),
                table,
            )
            return []
        return compute_diff(connection, table, columns)
    finally:
        connection.close()


def get_table_schema_dataframe(instance_type: str, table: str, engine, columns: list[str]):
    """Fetch column metadata rows for one table, return (column names, rows)."""
    if engine is None:
        return [], []
    validate_identifier(table)
    for column in columns:
        validate_identifier(column)
    dialect = getattr(getattr(engine, "dialect", None), "name", "")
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
