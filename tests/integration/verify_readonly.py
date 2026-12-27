"""Proves that duckdb ATTACH ... READ_ONLY rejects writes to a source file.

Runs in the sqlite-e2e CI job against one of the fixture databases
(issue #126): every write attempt through the read-only attachment must
be rejected by duckdb, and reads must still work. Exits 0 only when all
write attempts failed."""

import sys

import duckdb


def quote_path(path: str) -> str:
    """Quotes a path as a SQL string literal (doubles inner single quotes)."""
    return "'" + path.replace("'", "''") + "'"


def main() -> int:
    """Attaches the file READ_ONLY, expects writes rejected and reads working."""
    path = sys.argv[1]
    connection = duckdb.connect()
    connection.execute(f"ATTACH {quote_path(path)} AS probe (TYPE sqlite, READ_ONLY)")  # noqa: S608
    attempts = (
        "CREATE TABLE probe.write_probe (id INTEGER)",
        "INSERT INTO probe.identical_table VALUES (99, 'must-not-persist')",
    )
    rejected = 0
    for statement in attempts:
        try:
            connection.execute(statement)
        except duckdb.Error as error:
            print(f"rejected: {statement} -> {type(error).__name__}: {error}")
            rejected += 1
        else:
            print(f"NOT rejected: {statement}")
    rows = connection.execute("SELECT count(*) FROM probe.identical_table").fetchone()
    connection.close()
    if rows is None:
        print("read check failed: no row returned")
        return 1
    print(f"read check: identical_table holds {rows[0]} rows")
    if rejected != len(attempts):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
