"""Comparison helpers: schema diff via SQLAlchemy, data diff via DuckDB."""

import re
from urllib.parse import quote_plus

import duckdb
from sqlalchemy import text

IDENTIFIER_PATTERN = r"^[A-Za-z0-9_$]+$"

PROD_REF = "prod_ref"
TEST_REF = "test_ref"

ATTACH_TYPES = {"mysql": "mysql", "postgres": "postgres"}


def validate_identifier(identifier: str) -> str:
    """Return the identifier if it matches the safe pattern, raise otherwise."""
    if re.fullmatch(IDENTIFIER_PATTERN, identifier):
        return identifier
    raise ValueError(f"Unsafe SQL identifier: {identifier!r}")


def _quote_libpq(value: object) -> str:
    """Quote a value for a libpq conninfo string."""
    return "'" + str(value).replace("\\", "\\\\").replace("'", "\\'") + "'"


def attach_string(credentials) -> str:
    """Build a DuckDB ATTACH connection string for the credentials dialect."""
    engine = getattr(credentials, "engine", "mysql")
    if engine == "mysql":
        return (
            f"mysql://{quote_plus(str(credentials.user))}:{quote_plus(str(credentials.password))}"
            f"@{credentials.host}:{credentials.port}/{credentials.base}"
        )
    if engine == "postgres":
        return (
            f"host={_quote_libpq(credentials.host)} port={_quote_libpq(credentials.port)} "
            f"user={_quote_libpq(credentials.user)} password={_quote_libpq(credentials.password)} "
            f"dbname={_quote_libpq(credentials.base)}"
        )
    raise ValueError(f"Unsupported engine: {engine!r}, supported: {sorted(ATTACH_TYPES)}")


def build_diff_query(table: str, columns: list[str]) -> str:
    """Build the symmetric difference query between prod and test tables."""
    selected = ", ".join(columns)
    return (
        f"(SELECT {selected} FROM {PROD_REF}.{table} "
        f"EXCEPT SELECT {selected} FROM {TEST_REF}.{table}) "
        f"UNION ALL "
        f"(SELECT {selected} FROM {TEST_REF}.{table} "
        f"EXCEPT SELECT {selected} FROM {PROD_REF}.{table})"
    )


def compute_diff(connection, table: str, columns: list[str]) -> list[tuple]:
    """Execute the diff query on an already attached DuckDB connection."""
    validate_identifier(table)
    for column in columns:
        validate_identifier(column)
    rows = connection.execute(build_diff_query(table, columns)).fetchall()
    return list(rows)


def get_tables_diff(
    prod_credentials, test_credentials, table: str, columns: list[str], logger
) -> list[tuple]:
    """Compare table rows between two attached databases and return diff rows."""
    prod_engine = getattr(prod_credentials, "engine", "mysql")
    test_engine = getattr(test_credentials, "engine", "mysql")
    try:
        prod_type = ATTACH_TYPES[prod_engine]
        test_type = ATTACH_TYPES[test_engine]
    except KeyError:
        logger.error("Unsupported engine: %s, supported: %s", prod_engine, sorted(ATTACH_TYPES))
        return []
    connection = duckdb.connect()
    try:
        connection.execute(
            f"ATTACH '{attach_string(prod_credentials)}' AS {PROD_REF} (TYPE {prod_type})"
        )
        connection.execute(
            f"ATTACH '{attach_string(test_credentials)}' AS {TEST_REF} (TYPE {test_type})"
        )
        return compute_diff(connection, table, columns)
    except duckdb.Error:
        logger.exception("DuckDB comparison failed for table %s", table)
        return []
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


def get_schema_diff(prod_instance, test_instance, table: str, columns: list[str], logger):
    """Compare table metadata between prod and test, return (column names, diff rows)."""
    prod_names, prod_rows = get_table_schema_dataframe(
        prod_instance.credentials.base, table, prod_instance.engine, columns
    )
    test_names, test_rows = get_table_schema_dataframe(
        test_instance.credentials.base, table, test_instance.engine, columns
    )
    if len(prod_names) != len(test_names):
        logger.warning("Schema column lists differ for table %s", table)
    diff_rows = sorted(set(map(tuple, prod_rows)) ^ set(map(tuple, test_rows)))
    return prod_names, diff_rows
