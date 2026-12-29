"""Tests for the incremental comparison modes (issue #131)"""

import logging
import os
import sqlite3
import threading
from datetime import datetime
from types import SimpleNamespace

import duckdb
import pytest
from sqlalchemy import create_engine

from configuration.sql_variables import CompareOptions, SqlVariables
from helpers import df_compare_helper, incremental_helper

LOGGER = logging.getLogger("test_incremental")


def test_marks_round_trip(tmp_path):
    """update_mark persists marks atomically; None values are skipped"""
    path = str(tmp_path / "marks.json")
    incremental_helper.update_mark(path, "first", 10, LOGGER)
    incremental_helper.update_mark(path, "second", "2026-01-01", LOGGER)
    incremental_helper.update_mark(path, "third", None, LOGGER)
    assert incremental_helper.load_marks(path, LOGGER) == {
        "first": 10,
        "second": "2026-01-01",
    }


def test_marks_datetime_serialized_as_string(tmp_path):
    """A datetime mark (max over a timestamp watermark column) is stored
    as its string representation, not a TypeError (#131 review)"""
    path = str(tmp_path / "marks.json")
    incremental_helper.update_mark(path, "t1", datetime(2026, 3, 5, 12, 0), LOGGER)
    assert incremental_helper.load_marks(path, LOGGER) == {"t1": "2026-03-05 12:00:00"}
    assert not os.path.isfile(f"{path}.tmp")


def test_marks_empty_path_is_noop():
    """update_mark with an empty path does nothing instead of raising"""
    incremental_helper.update_mark("", "t1", 5, LOGGER)
    assert incremental_helper.load_marks("", LOGGER) == {}


def test_marks_corrupt_file_yields_empty(tmp_path):
    """A corrupt marks file degrades to an empty store with a warning"""
    path = str(tmp_path / "marks.json")
    with open(path, "w", encoding="utf-8") as file:
        file.write("{not json")
    assert incremental_helper.load_marks(path, LOGGER) == {}
    incremental_helper.update_mark(path, "first", 1, LOGGER)
    assert incremental_helper.load_marks(path, LOGGER) == {"first": 1}


def test_marks_thread_safety(tmp_path):
    """Concurrent mark updates from parallel workers all persist (#130)"""
    path = str(tmp_path / "marks.json")

    def update(index):
        incremental_helper.update_mark(path, f"table{index}", index, LOGGER)

    threads = [threading.Thread(target=update, args=(index,)) for index in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    marks = incremental_helper.load_marks(path, LOGGER)
    assert marks == {f"table{index}": index for index in range(8)}


def test_watermark_condition_literals():
    """Numbers render as-is, strings are SQL-quoted; the builder qualifies
    the column with the branch alias when one is given"""
    number = df_compare_helper.watermark_condition("id", 5)
    string = df_compare_helper.watermark_condition("day", "2026-01-01")
    assert number("p") == 'p."id" > 5'
    assert number(None) == '"id" > 5'
    assert string(None) == "\"day\" > '2026-01-01'"


def test_build_diff_query_condition():
    """The watermark filter is applied to both EXCEPT ALL branches"""
    query = df_compare_helper.build_diff_query("t1", ["a"], lambda _alias: '"a" > 5')
    assert query.count('WHERE "a" > 5') == 4
    assert "EXCEPT ALL" in query


def test_build_pk_diff_query_condition():
    """The filter reaches all three classified branches with the right
    branch alias"""
    seen = []

    def condition_of(alias):
        seen.append(alias)
        return f'{alias}."id" IN (0, 2)'

    query = df_compare_helper.build_pk_diff_query("t1", ["id", "v"], ["id"], condition_of)
    assert query.count('"id" IN (0, 2)') == 3
    assert seen == ["p", "t", "p"]
    plain = df_compare_helper.build_pk_diff_query("t1", ["id", "v"], ["id"])
    assert "IN (0, 2)" not in plain


def test_checksum_ranges_bounds():
    """Bucket count grows with rows and clamps to 4..64"""
    assert df_compare_helper.checksum_ranges(0) == 4
    assert df_compare_helper.checksum_ranges(1_000_000) == 4
    assert df_compare_helper.checksum_ranges(1_500_000) == 6
    assert df_compare_helper.checksum_ranges(100_000_000) == 64


def test_resolve_watermark_column():
    """Table entry wins over 'default'; non-comparable column warns"""
    sql_variables = SqlVariables(LOGGER)
    columns = ["id", "day"]
    configured = {"first": "day", "default": "id"}
    assert sql_variables.resolve_watermark_column("first", columns, configured) == "day"
    assert sql_variables.resolve_watermark_column("second", columns, configured) == "id"
    assert sql_variables.resolve_watermark_column("first", columns, {"first": "missing"}) is None
    assert sql_variables.resolve_watermark_column("first", columns, {}) is None
    assert sql_variables.resolve_watermark_column("first", columns, None) is None


def test_checksum_enabled_flag():
    """Per-table switch overrides the 'default' entry"""
    sql_variables = SqlVariables(LOGGER)
    enabled = sql_variables.checksum_enabled
    assert enabled("t1", {"default": True})
    assert not enabled("t1", {"t1": False, "default": True})
    assert not enabled("t1", {})


def make_sql_variables():
    """SqlVariables with truthy engines and one comparable table"""
    sql_variables = SqlVariables(LOGGER)
    sql_variables.prod.engine = create_engine("sqlite://")
    sql_variables.test.engine = create_engine("sqlite://")
    sql_variables.tables.all = {"t1": ["id", "value"]}
    return sql_variables


def test_compare_data_watermark_mode(tmp_path, monkeypatch):
    """A stored mark routes the table into the watermark diff and the
    fresh mark lands in the marks file"""
    sql_variables = make_sql_variables()
    marks_path = str(tmp_path / "marks.json")
    incremental_helper.update_mark(marks_path, "t1", 5, LOGGER)

    def fake_incremental(run, wm, mark, _limits):
        assert run.key_columns == ["id"]
        assert wm == "id"
        assert mark == 5
        return [("missing in test", 7, "x")], 9

    monkeypatch.setattr(df_compare_helper, "get_incremental_diff", fake_incremental)
    columns, rows = sql_variables.compare_data(
        "t1",
        options=CompareOptions(
            keys={"default": ["id"]},
            watermarks={"default": "id"},
            marks_path=marks_path,
        ),
    )
    assert columns == ["Change", "id", "value"]
    assert rows == [("missing in test", 7, "x")]
    assert incremental_helper.load_marks(marks_path, LOGGER) == {"t1": 9}


def test_compare_data_checksum_equal_skips_full(tmp_path, monkeypatch):
    """Equal checksum buckets skip the full comparison entirely"""
    sql_variables = make_sql_variables()
    marks_path = str(tmp_path / "marks.json")

    def fail_full(*_args, **_kwargs):
        raise AssertionError("full comparison must be skipped")

    monkeypatch.setattr(df_compare_helper, "get_differing_buckets", lambda *a, **k: ([], 4))
    monkeypatch.setattr(df_compare_helper, "get_pk_tables_diff", fail_full)
    monkeypatch.setattr(df_compare_helper, "get_bucket_diff", fail_full)
    columns, rows = sql_variables.compare_data(
        "t1",
        options=CompareOptions(
            keys={"default": ["id"]},
            checksums={"default": True},
            marks_path=marks_path,
        ),
    )
    assert columns == ["Change", "id", "value"]
    assert not rows


def test_compare_data_checksum_needs_keys(tmp_path, monkeypatch, caplog):
    """Checksum mode without key columns falls back to the full diff
    with a warning (#131 review)"""
    sql_variables = make_sql_variables()
    marks_path = str(tmp_path / "marks.json")

    def fail_buckets(*_args, **_kwargs):
        raise AssertionError("checksum pass requires key columns")

    monkeypatch.setattr(df_compare_helper, "get_differing_buckets", fail_buckets)
    monkeypatch.setattr(
        df_compare_helper,
        "get_tables_diff",
        lambda *_args, **_kwargs: [(1, "a")],
    )
    with caplog.at_level(logging.WARNING):
        columns, rows = sql_variables.compare_data(
            "t1",
            options=CompareOptions(
                checksums={"default": True},
                marks_path=marks_path,
            ),
        )
    assert columns == ["id", "value"]
    assert rows == [(1, "a")]
    assert any("no key columns are configured" in message for message in caplog.messages)


def test_compare_data_watermark_wins_over_checksum(tmp_path, monkeypatch):
    """A stored mark routes the table into the watermark mode even when
    checksums are enabled for it"""
    sql_variables = make_sql_variables()
    marks_path = str(tmp_path / "marks.json")
    incremental_helper.update_mark(marks_path, "t1", 5, LOGGER)

    def fail_buckets(*_args, **_kwargs):
        raise AssertionError("watermark mode must win over checksums")

    monkeypatch.setattr(df_compare_helper, "get_differing_buckets", fail_buckets)
    monkeypatch.setattr(
        df_compare_helper,
        "get_incremental_diff",
        lambda *_args, **_kwargs: ([("missing in test", 7, "x")], 6),
    )
    _columns, rows = sql_variables.compare_data(
        "t1",
        options=CompareOptions(
            keys={"default": ["id"]},
            watermarks={"default": "id"},
            checksums={"default": True},
            marks_path=marks_path,
        ),
    )
    assert rows == [("missing in test", 7, "x")]
    assert incremental_helper.load_marks(marks_path, LOGGER) == {"t1": 6}


def test_compare_data_checksum_used_without_mark(tmp_path, monkeypatch):
    """Without a stored mark the checksum mode runs even with watermarks set"""

    sql_variables = make_sql_variables()
    marks_path = str(tmp_path / "marks.json")

    def fail_incremental(*_args, **_kwargs):
        raise AssertionError("checksum mode must run while no mark is stored")

    monkeypatch.setattr(df_compare_helper, "get_incremental_diff", fail_incremental)
    monkeypatch.setattr(df_compare_helper, "get_differing_buckets", lambda *_a, **_k: ([1], 4))
    monkeypatch.setattr(
        df_compare_helper,
        "get_bucket_diff",
        lambda *_args, **_kwargs: [("updated", 3, "b")],
    )
    _columns, rows = sql_variables.compare_data(
        "t1",
        options=CompareOptions(
            keys={"default": ["id"]},
            watermarks={"default": "id"},
            checksums={"default": True},
            marks_path=marks_path,
        ),
    )
    assert rows == [("updated", 3, "b")]


def test_compare_data_drift_skip_keeps_mark(tmp_path, monkeypatch):
    """The schema-drift skip returns the stored mark unchanged, so the
    mark file is not advanced by a failed run (#131 review)"""
    sql_variables = make_sql_variables()
    marks_path = str(tmp_path / "marks.json")
    incremental_helper.update_mark(marks_path, "t1", 5, LOGGER)
    monkeypatch.setattr(df_compare_helper, "get_incremental_diff", lambda *_a, **_k: ([], 5))
    _columns, rows = sql_variables.compare_data(
        "t1",
        options=CompareOptions(
            keys={"default": ["id"]},
            watermarks={"default": "id"},
            marks_path=marks_path,
        ),
    )
    assert not rows
    assert incremental_helper.load_marks(marks_path, LOGGER) == {"t1": 5}


def test_watermark_condition_escapes_injected_mark():
    """A string mark with a quote cannot break out of the SQL literal"""
    condition = df_compare_helper.watermark_condition("id", "5' OR '1'='1")
    assert condition(None) == "\"id\" > '5'' OR ''1''=''1'"
    assert condition("p") == "p.\"id\" > '5'' OR ''1''=''1'"


def test_compare_data_first_run_updates_mark(tmp_path, monkeypatch):
    """Without a stored mark the table compares fully, then the mark is
    fetched from prod and stored"""
    sql_variables = make_sql_variables()
    marks_path = str(tmp_path / "marks.json")
    monkeypatch.setattr(
        df_compare_helper,
        "get_pk_tables_diff",
        lambda *_args, **_kwargs: [("missing in test", 4, "d")],
    )
    monkeypatch.setattr(df_compare_helper, "max_watermark", lambda *_args: 42)
    _columns, rows = sql_variables.compare_data(
        "t1",
        options=CompareOptions(
            keys={"default": ["id"]},
            watermarks={"default": "id"},
            marks_path=marks_path,
        ),
    )
    assert rows == [("missing in test", 4, "d")]
    assert incremental_helper.load_marks(marks_path, LOGGER) == {"t1": 42}


def _skip_without_sqlite_extension():
    """Skips when the duckdb sqlite extension cannot be loaded (network-less CI)."""
    connection = duckdb.connect()
    try:
        connection.execute("LOAD sqlite")
    except duckdb.Error:
        pytest.skip("duckdb sqlite extension not available")
    finally:
        connection.close()


def _make_sqlite_pair(tmp_path, prod_rows, test_rows):
    """Creates prod/test sqlite files with one two-column table, returns paths."""
    prod_path, test_path = str(tmp_path / "prod.db"), str(tmp_path / "test.db")
    for path, rows in ((prod_path, prod_rows), (test_path, test_rows)):
        connection = sqlite3.connect(path)
        connection.execute("CREATE TABLE t1 (id INTEGER, value TEXT)")
        connection.executemany("INSERT INTO t1 VALUES (?, ?)", rows)
        connection.commit()
        connection.close()
    return prod_path, test_path


def _sqlite_credentials(paths):
    return (
        SimpleNamespace(engine="sqlite", base=paths[0]),
        SimpleNamespace(engine="sqlite", base=paths[1]),
    )


def test_incremental_diff_watermark_end_to_end(tmp_path):
    """Watermark run compares only rows above the mark and returns the
    fresh mark (two sqlite files through ATTACH TYPE sqlite)"""
    _skip_without_sqlite_extension()
    paths = _make_sqlite_pair(
        tmp_path, [(1, "a"), (2, "b"), (3, "c")], [(1, "a"), (2, "b"), (3, "c")]
    )
    prod, test = _sqlite_credentials(paths)
    rows, mark = df_compare_helper.get_incremental_diff(
        df_compare_helper.DiffRun(prod, test, "t1", ["id", "value"], ["id"], LOGGER), "id", 0
    )
    assert not rows
    assert mark == 3
    connection = sqlite3.connect(paths[0])
    connection.executemany("INSERT INTO t1 VALUES (?, ?)", [(4, "d"), (5, "e")])
    connection.commit()
    connection.close()
    rows, mark = df_compare_helper.get_incremental_diff(
        df_compare_helper.DiffRun(prod, test, "t1", ["id", "value"], ["id"], LOGGER), "id", 3
    )
    assert sorted(rows) == [("missing in test", 4, "d"), ("missing in test", 5, "e")]
    assert mark == 5


def test_incremental_diff_watermark_misses_old_updates(tmp_path):
    """Documented accuracy trade-off: an in-place UPDATE of a row below
    the mark is invisible to the watermark window"""
    _skip_without_sqlite_extension()
    paths = _make_sqlite_pair(tmp_path, [(1, "a"), (2, "b")], [(1, "a"), (2, "b")])
    prod, test = _sqlite_credentials(paths)
    connection = sqlite3.connect(paths[0])
    connection.execute("UPDATE t1 SET value = 'changed' WHERE id = 1")
    connection.commit()
    connection.close()
    rows, mark = df_compare_helper.get_incremental_diff(
        df_compare_helper.DiffRun(prod, test, "t1", ["id", "value"], ["id"], LOGGER), "id", 2
    )
    assert not rows
    assert mark == 2


def test_differing_buckets_end_to_end(tmp_path):
    """Equal tables produce no differing buckets; a changed row lands in
    one bucket and the restricted diff returns exactly that row"""
    _skip_without_sqlite_extension()
    paths = _make_sqlite_pair(tmp_path, [(1, "a"), (2, "b")], [(1, "a"), (2, "b")])
    prod, test = _sqlite_credentials(paths)
    buckets, ranges = df_compare_helper.get_differing_buckets(
        df_compare_helper.DiffRun(prod, test, "t1", ["id", "value"], ["id"], LOGGER)
    )
    assert buckets == []
    connection = sqlite3.connect(paths[1])
    connection.execute("UPDATE t1 SET value = 'b2' WHERE id = 2")
    connection.commit()
    connection.close()
    buckets, ranges = df_compare_helper.get_differing_buckets(
        df_compare_helper.DiffRun(prod, test, "t1", ["id", "value"], ["id"], LOGGER)
    )
    assert len(buckets) == 1
    assert ranges >= 4
    rows = df_compare_helper.get_bucket_diff(
        df_compare_helper.DiffRun(prod, test, "t1", ["id", "value"], ["id"], LOGGER),
        ranges,
        buckets,
    )
    assert sorted(rows) == [("updated", 2, "b")]


def test_max_watermark_sqlite_end_to_end(tmp_path):
    """max_watermark reads the current watermark value from prod"""
    _skip_without_sqlite_extension()
    paths = _make_sqlite_pair(tmp_path, [(1, "a"), (5, "e")], [(1, "a")])
    prod, _test = _sqlite_credentials(paths)
    assert df_compare_helper.max_watermark(prod, "t1", "id") == 5
