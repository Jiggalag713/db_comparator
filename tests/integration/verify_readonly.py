"""Proves that read-only comparator connections reject writes to sources.

Runs in the e2e CI jobs against fixture databases (issue #126): the script
attaches the target READ_ONLY through duckdb, attempts schema and data
writes plus a destructive drop, and expects every attempt to be rejected
with a read-only error while reads keep working. Exits 0 only when all
write attempts failed. mysql and postgres targets reuse the production
attach_string rendering."""

import argparse
import sys
from types import SimpleNamespace

import duckdb

from helpers.df_compare_helper import attach_string

PROBE_REF = "probe"


def quote_string(value: str) -> str:
    """Quotes a value as a SQL string literal (doubles inner single quotes)."""
    return "'" + value.replace("'", "''") + "'"


def quote_identifier(name: str) -> str:
    """Double-quotes a SQL identifier (doubles inner double quotes)."""
    return '"' + name.replace('"', '""') + '"'


def build_attach_statement(args: argparse.Namespace) -> str:
    """Builds the READ_ONLY ATTACH statement for the requested engine.

    sqlite attaches a file path; mysql and postgres attach through the
    production attach_string rendering (URI / libpq conninfo)."""
    if args.engine == "sqlite":
        target = quote_string(args.base)
    else:
        credentials = SimpleNamespace(
            engine=args.engine,
            host=args.host,
            port=args.port,
            user=args.user,
            password=args.password,
            base=args.base,
        )
        target = quote_string(attach_string(credentials))
    return f"ATTACH {target} AS {PROBE_REF} (TYPE {args.engine}, READ_ONLY)"


def probe_write(connection, statement: str) -> bool:
    """Runs one write attempt; True when rejected as read-only.

    Any other error is a probe failure: the statement got past the
    read-only check, so the enforcement is broken."""
    try:
        connection.execute(statement)
    except duckdb.Error as error:
        if "read-only" in str(error):
            print(f"rejected: {error}")
            return True
        print(f"FAILED (unexpected error): {error}")
        return False
    print(f"FAILED (not rejected): {statement}")
    return False


def parse_args() -> argparse.Namespace:
    """Parses the engine and connection arguments of the probe."""
    parser = argparse.ArgumentParser(description="Read-only enforcement probe (issue #126)")
    parser.add_argument("--engine", choices=("sqlite", "mysql", "postgres"), required=True)
    parser.add_argument("--base", required=True, help="sqlite file path or server database name")
    parser.add_argument("--host", default="127.0.0.1", help="Server host (ignored for sqlite)")
    parser.add_argument("--port", default="", help="Server port (ignored for sqlite)")
    parser.add_argument("--user", default="", help="Server user (ignored for sqlite)")
    parser.add_argument("--password", default="", help="Server password (ignored for sqlite)")
    return parser.parse_args()


def main() -> int:
    """Attaches the target READ_ONLY, proves writes rejected and reads working."""
    args = parse_args()
    connection = duckdb.connect()
    try:
        connection.execute(build_attach_statement(args))
        table_row = connection.execute(
            "SELECT table_name FROM duckdb_tables() "
            "WHERE database_name = 'probe' AND schema_name NOT IN "
            "('information_schema', 'pg_catalog', 'performance_schema', 'mysql', 'sys') "
            "ORDER BY table_name LIMIT 1"
        ).fetchone()
        if table_row is None:
            print(f"probe failed: no tables discovered in the attached {PROBE_REF} database")
            return 1
        qualified = f"{PROBE_REF}.{quote_identifier(str(table_row[0]))}"
        column_count = len(connection.execute(f"DESCRIBE {qualified}").fetchall())
        nulls = ", ".join("NULL" for _ in range(column_count))
        attempts = (
            "CREATE TABLE probe.write_probe (id INTEGER)",
            f"INSERT INTO {qualified} VALUES ({nulls})",
            f"DROP TABLE {qualified}",
        )
        rejected = sum(probe_write(connection, statement) for statement in attempts)
        rows = connection.execute(f"SELECT count(*) FROM {qualified}").fetchone()
    finally:
        connection.close()
    if rows is None:
        print("read check failed: no row returned")
        return 1
    print(f"read check: {qualified} holds {rows[0]} rows")
    if rejected != len(attempts):
        return 1
    print("all write attempts were rejected as read-only")
    return 0


if __name__ == "__main__":
    sys.exit(main())
