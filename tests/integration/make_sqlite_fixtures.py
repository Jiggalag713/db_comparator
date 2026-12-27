"""Creates sqlite fixture databases and a headless config for the sqlite-e2e CI job.

Both fixture databases are written under tests/resources/sqlite_it/ and the
generated config.json points at them with absolute paths, so headless.py can
run from the repository root without environment setup (issue #110)."""

import json
import os
import sqlite3

OUT_DIR = os.path.join("tests", "resources", "sqlite_it")

PROD_ROWS = {
    "identical_table": [(1, "a"), (2, "b")],
    "one_addition_record": [(1, "a"), (2, "b")],
    "one_differ_record": [(1, "x"), (2, "y")],
    "different_types": [],
    "index_divergence": [(1, 1), (2, 2)],
}
TEST_ROWS = {
    "identical_table": [(1, "a"), (2, "b")],
    "one_addition_record": [(1, "a")],
    "one_differ_record": [(1, "x2"), (2, "y")],
    "different_types": [],
    "index_divergence": [(1, 1), (2, 2)],
}
SCHEMAS = {
    "identical_table": "id INTEGER, name TEXT",
    "one_addition_record": "id INTEGER, name TEXT",
    "one_differ_record": "id INTEGER, value TEXT",
    # same column names, different declared types (zero rows on both sides)
    "different_types": "id INTEGER, note TEXT",
    # same columns and data on both sides; prod carries an extra index and
    # an extra foreign key (issue #129: schema object comparison)
    "index_divergence": (
        "id INTEGER, ref_id INTEGER, FOREIGN KEY(ref_id) REFERENCES identical_table(id)"
    ),
}
TEST_SCHEMAS = dict(SCHEMAS)
TEST_SCHEMAS["different_types"] = "id INTEGER, note INTEGER"
TEST_SCHEMAS["index_divergence"] = "id INTEGER, ref_id INTEGER"


def add_divergence_index(db_path: str) -> None:
    """Creates the prod-only index on index_divergence."""
    connection = sqlite3.connect(db_path)
    try:
        connection.execute("create index idx_div_ref on index_divergence (ref_id)")
        connection.commit()
    finally:
        connection.close()


def fill(db_path: str, schemas: dict, rows: dict) -> None:
    """Creates the fixture tables and inserts the canned rows."""
    connection = sqlite3.connect(db_path)
    try:
        for table, columns in schemas.items():
            connection.execute(f"create table {table} ({columns})")
            connection.executemany(
                f"insert into {table} values ({', '.join('?' * 2)})", rows[table]
            )
        connection.commit()
    finally:
        connection.close()


def main() -> None:
    """Builds prod.db, test.db and config.json under tests/resources/sqlite_it."""
    os.makedirs(OUT_DIR, exist_ok=True)
    prod_path = os.path.abspath(os.path.join(OUT_DIR, "prod.db"))
    test_path = os.path.abspath(os.path.join(OUT_DIR, "test.db"))
    for path in (prod_path, test_path):
        if os.path.exists(path):
            os.remove(path)
    fill(prod_path, SCHEMAS, PROD_ROWS)
    fill(test_path, TEST_SCHEMAS, TEST_ROWS)
    add_divergence_index(prod_path)
    config = {
        "prod.engine": "sqlite",
        "prod.base": prod_path,
        "test.engine": "sqlite",
        "test.base": test_path,
        "included": {
            "identical_table": ["id", "name"],
            "one_addition_record": ["id", "name"],
            "one_differ_record": ["id", "value"],
            "different_types": ["id", "note"],
            "index_divergence": ["id", "ref_id"],
        },
        "excluded": {},
        "keys": {"one_differ_record": ["id"]},
        "schema_columns": ["COLUMN_NAME", "ORDINAL_POSITION", "IS_NULLABLE", "DATA_TYPE"],
        "logging_level": 10,
        "comparing_step": "1",
        "depth_report_check": "7",
        "retry_attempts": "3",
        "strings_amount": "5",
        "table_timeout": "10000",
        "check_entities": True,
        "check_reports": True,
        "check_schema": True,
        "fail_fast": False,
        "report_check_type": "detailed",
    }
    config_path = os.path.join(OUT_DIR, "config.json")
    with open(config_path, "w", encoding="utf-8") as handle:
        json.dump(config, handle, indent=2)
    print(f"Sqlite fixtures ready: {prod_path}, {test_path}, {config_path}")


if __name__ == "__main__":
    main()
