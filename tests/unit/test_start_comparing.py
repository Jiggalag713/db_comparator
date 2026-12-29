"""Module contains tests for start_comparing"""

import csv
import json
import logging
import os
import threading
from datetime import timedelta
from types import SimpleNamespace

from helpers.schema_objects import INDEX_COLUMNS, SchemaDiffResult
from logic import start_comparing as start_comparing_module
from logic.start_comparing import (
    _as_int,
    CsvOptions,
    PhaseContext,
    build_index_rows,
    build_tables_summary,
    check_table_data,
    check_table_metadata,
    check_tables_data,
    check_tables_metadata,
    completed_percent,
    csv_limit,
    make_parallel_progress,
    resolve_workers,
    start,
    table_status,
    write_summary,
)

LOGGER = logging.getLogger("test_start_comparing")


class FakeProgressWindow:
    """Captures thread-safe progress window calls"""

    def __init__(self):
        self.calls = []

    def set_comparing_title(self, title):
        """Records title call"""
        self.calls.append(("title", title))

    def set_schema_progress(self, completed):
        """Records schema progress call"""
        self.calls.append(("schema_progress", completed))

    def set_schema_label(self, message):
        """Records schema label call"""
        self.calls.append(("schema_label", message))

    def set_data_progress(self, completed):
        """Records data progress call"""
        self.calls.append(("data_progress", completed))

    def set_data_label(self, message):
        """Records data label call"""
        self.calls.append(("data_label", message))

    def set_result_label(self, _message, link):
        """Records result label call"""
        self.calls.append(("result_label", link))

    def set_inventory_label(self, _message, link):
        """Records inventory label call"""
        self.calls.append(("inventory_label", link))

    def set_index_label(self, _message, link):
        """Records summary page label call"""
        self.calls.append(("index_label", link))


def make_variables(result_dir, result, tables=None):
    """Builds variables mock with predefined comparison result"""
    return SimpleNamespace(
        default_values=SimpleNamespace(
            schema=SimpleNamespace(selected=["column_name"]),
            checks_customization={"check_schema": True, "fail_fast": False, "export_csv": False},
            stores=SimpleNamespace(keys={}, watermarks={}, checksums={}),
            report=SimpleNamespace(template=None, rendered=None),
            constants={"comparing_step": None, "table_timeout": None},
        ),
        sql_variables=SimpleNamespace(
            logger=LOGGER,
            tables=SimpleNamespace(
                get_compare=lambda: tables if tables is not None else ["first"],
                missing={},
                hard_excluded={},
                structure_drift={},
            ),
            columns=SimpleNamespace(excluded=[]),
            compare_table_metadata=lambda table, columns: result,
            compare_data=lambda table, *args, **_kwargs: result,
        ),
        system_config=SimpleNamespace(
            directories=SimpleNamespace(
                service_dir=f"{result_dir}{os.sep}",
                metadata_dir=f"{result_dir}{os.sep}",
                data_dir=f"{result_dir}{os.sep}",
                result_dir=f"{result_dir}{os.sep}",
            )
        ),
    )


def make_failing_variables(result_dir, exception, tables=None):
    """Builds variables mock whose comparisons always raise"""
    variables = make_variables(result_dir, ([], []), tables)

    def fail(*_args, **_kwargs):
        """Simulate a broken comparison"""
        raise exception

    variables.sql_variables.compare_table_metadata = fail
    variables.sql_variables.compare_data = fail
    return variables


def test_check_tables_metadata_empty():
    """check_tables_metadata returns zero timedelta and no counts for empty list"""
    variables = SimpleNamespace(sql_variables=SimpleNamespace(logger=LOGGER))
    elapsed, counts, errors = check_tables_metadata(variables, [], None)
    assert elapsed == timedelta(0)
    assert not counts
    assert not errors


def test_check_tables_data_empty():
    """check_tables_data returns zero timedelta and no counts for empty list"""
    variables = SimpleNamespace(sql_variables=SimpleNamespace(logger=LOGGER))
    elapsed, counts, errors = check_tables_data(variables, [], None)
    assert elapsed == timedelta(0)
    assert not counts
    assert not errors


def test_check_table_metadata(tmp_path):
    """check_table_metadata writes diff to file and updates progress"""
    diff = (["column_name"], [("a",)])
    variables = make_variables(tmp_path, diff)
    progress = FakeProgressWindow()
    errors: dict = {}
    check_table_metadata(PhaseContext(["first"], variables, progress), "first", errors)
    assert (tmp_path / "first.html").exists()
    assert ("schema_progress", 100) in progress.calls
    assert ("result_label", True) in progress.calls
    assert not errors


def test_check_table_data(tmp_path):
    """check_table_data writes diff to file and updates progress"""
    diff = (["a"], [(1,), (2,)])
    variables = make_variables(tmp_path, diff)
    progress = FakeProgressWindow()
    errors: dict = {}
    check_table_data(PhaseContext(["first"], variables, progress), "first", errors)
    assert (tmp_path / "first.html").exists()
    assert ("data_progress", 100) in progress.calls
    assert ("result_label", True) in progress.calls
    assert not errors


def test_check_table_data_captures_failure(tmp_path):
    """A failing comparison is recorded as an error instead of aborting the run"""
    variables = make_failing_variables(tmp_path, RuntimeError("boom"))
    progress = FakeProgressWindow()
    errors: dict = {}
    count = check_table_data(PhaseContext(["first"], variables, progress), "first", errors)
    assert count == 0
    assert "first" in errors
    assert "boom" in errors["first"]
    assert not (tmp_path / "first.html").exists()
    assert ("data_progress", 100) in progress.calls


def test_check_table_metadata_captures_failure(tmp_path):
    """A failing metadata comparison is recorded as an error"""
    variables = make_failing_variables(tmp_path, ValueError("bad identifier"))
    progress = FakeProgressWindow()
    errors: dict = {}
    count = check_table_metadata(PhaseContext(["first"], variables, progress), "first", errors)
    assert count == 0
    assert "first" in errors
    assert not (tmp_path / "first.html").exists()


def test_check_table_data_no_diff(tmp_path):
    """check_table_data does not write file when tables are equal"""
    variables = make_variables(tmp_path, ([], []))
    progress = FakeProgressWindow()
    check_table_data(PhaseContext(["first"], variables, progress), "first", {})
    assert not (tmp_path / "first.html").exists()
    assert ("result_label", True) not in progress.calls


def test_check_table_metadata_no_diff(tmp_path):
    """check_table_metadata does not write file when schemas are equal"""
    variables = make_variables(tmp_path, ([], []))
    progress = FakeProgressWindow()
    check_table_metadata(PhaseContext(["first"], variables, progress), "first", {})
    assert not (tmp_path / "first.html").exists()
    assert ("result_label", True) not in progress.calls


def test_check_tables_metadata_progress(tmp_path):
    """Full loop over two tables reports 50% then 100%, writes both files, counts diffs"""
    diff = (["column_name"], [("a",)])
    variables = make_variables(tmp_path, diff)
    progress = FakeProgressWindow()
    elapsed, counts, errors = check_tables_metadata(variables, ["first", "second"], progress)
    assert (tmp_path / "first.html").exists()
    assert (tmp_path / "second.html").exists()
    assert ("schema_progress", 50) in progress.calls
    assert ("schema_progress", 100) in progress.calls
    assert counts == {"first": 1, "second": 1}
    assert not errors
    assert elapsed > timedelta(0)


def test_start_returns_summary(tmp_path):
    """start() returns per-table summary with schema and data diff counts"""
    diff = (["a"], [(1,)])
    variables = make_variables(tmp_path, diff)
    summary = start(variables, None)
    assert summary == {
        "tables": {"first": {"schema_diff_rows": 1, "data_diff_rows": 1}},
        "errors": {},
        "views_diff_rows": None,
        "inventory": {
            "missing_in_prod": [],
            "missing_in_test": [],
            "skipped_with_reason": {},
            "structure_drift": {},
        },
    }


def test_start_summary_schema_disabled(tmp_path):
    """start() puts None for schema counts when schema checking is disabled"""
    diff = (["a"], [(1,)])
    variables = make_variables(tmp_path, diff)
    variables.default_values.checks_customization = {"check_schema": False}
    summary = start(variables, None)
    assert summary == {
        "tables": {"first": {"schema_diff_rows": None, "data_diff_rows": 1}},
        "errors": {},
        "views_diff_rows": None,
        "inventory": {
            "missing_in_prod": [],
            "missing_in_test": [],
            "skipped_with_reason": {},
            "structure_drift": {},
        },
    }


def test_start_summary_empty_diff(tmp_path):
    """start() reports zero counts and no schema counts when diff is empty"""
    variables = make_variables(tmp_path, ([], []))
    summary = start(variables, None)
    assert summary == {
        "tables": {"first": {"schema_diff_rows": 0, "data_diff_rows": 0}},
        "errors": {},
        "views_diff_rows": None,
        "inventory": {
            "missing_in_prod": [],
            "missing_in_test": [],
            "skipped_with_reason": {},
            "structure_drift": {},
        },
    }


def test_start_returns_inventory(tmp_path):
    """start() exposes composition mismatches in the inventory section (#101)"""
    variables = make_variables(tmp_path, ([], []))
    variables.sql_variables.tables.missing["prod"] = ["only_on_test_side"]
    variables.sql_variables.tables.missing["test"] = ["only_on_prod_side"]
    variables.sql_variables.tables.hard_excluded = {"drifted": "Uniq columns for table drifted"}
    variables.sql_variables.tables.structure_drift = {"inc": "Uniq columns for table inc"}
    summary = start(variables, None)
    assert summary["inventory"] == {
        "missing_in_prod": ["only_on_test_side"],
        "missing_in_test": ["only_on_prod_side"],
        "skipped_with_reason": {"drifted": "Uniq columns for table drifted"},
        "structure_drift": {"inc": "Uniq columns for table inc"},
    }


def test_start_writes_inventory_report(tmp_path):
    """start() writes inventory.html next to the reports (#101)"""
    variables = make_variables(tmp_path, ([], []))
    variables.sql_variables.tables.missing["prod"] = ["ghost"]
    start(variables, None)
    content = (tmp_path / "inventory.html").read_text(encoding="utf-8")
    assert "Missing in prod" in content
    assert "ghost" in content


def test_start_reports_inventory_link(tmp_path):
    """Dedicated inventory label receives the link when composition differs (#101)"""
    variables = make_variables(tmp_path, ([], []))
    variables.sql_variables.tables.hard_excluded = {"drifted": "reason"}
    progress = FakeProgressWindow()
    start(variables, progress)
    assert ("inventory_label", True) in progress.calls


def test_start_writes_index_report(tmp_path):
    """start() writes index.html with statuses, totals and report links (#102)"""
    diff = (["a"], [(1,)])
    variables = make_variables(tmp_path, diff)
    start(variables, None)
    content = (tmp_path / "index.html").read_text(encoding="utf-8")
    assert "Comparison summary" in content
    assert "Schema and data differ" in content
    assert "metadata/first.html" in content
    assert "data/first.html" in content
    assert "inventory.html" in content


def test_start_index_clean_state(tmp_path):
    """Index shows Identical status and no report links when nothing differs (#102)"""
    variables = make_variables(tmp_path, ([], []))
    start(variables, None)
    content = (tmp_path / "index.html").read_text(encoding="utf-8")
    assert "Identical" in content
    assert "Schema and data differ" not in content
    assert "Schema differs" not in content
    assert "&mdash;" in content
    assert 'href="metadata/' not in content
    assert 'href="data/' not in content


def test_start_index_lists_errors(tmp_path):
    """Failed tables are listed in the index errors block (#102)"""
    variables = make_failing_variables(tmp_path, RuntimeError("attach failed"))
    start(variables, None)
    content = (tmp_path / "index.html").read_text(encoding="utf-8")
    assert "Failed" in content
    assert "attach failed" in content


def test_start_publishes_index_link(tmp_path):
    """Dedicated summary page label receives the index link (#102)"""
    variables = make_variables(tmp_path, ([], []))
    progress = FakeProgressWindow()
    start(variables, progress)
    assert ("index_label", True) in progress.calls


def test_table_status_combinations():
    """Status string reflects error, schema-only, data-only, both and clean"""
    assert table_status(0, 0, "RuntimeError: x") == "Failed"
    assert table_status(1, 2, None) == "Schema and data differ"
    assert table_status(1, 0, None) == "Schema differs"
    assert table_status(0, 3, None) == "Data differs"
    assert table_status(0, 0, None) == "Identical"
    assert table_status(None, 0, None) == "Data identical (schema not checked)"
    assert table_status(None, 3, None) == "Data differs"
    assert table_status(None, None, None) == "Skipped (not compared)"
    assert table_status(0, None, None) == "Skipped (not compared)"


def test_build_index_rows_links():
    """Report links follow diff counts and tables are sorted (#102)"""
    rows = build_index_rows(["b", "a"], {"a": 1}, {"b": 2}, {})
    assert [row["table"] for row in rows] == ["a", "b"]
    assert rows[0]["schema_link"] == "metadata/a.html"
    assert rows[0]["data_link"] is None
    assert rows[1]["schema_link"] is None
    assert rows[1]["data_link"] == "data/b.html"


def test_start_no_inventory_link_when_clean(tmp_path):
    """No inventory link is published when all tables are present and comparable"""
    variables = make_variables(tmp_path, ([], []))
    progress = FakeProgressWindow()
    start(variables, progress)
    assert ("inventory_label", True) not in progress.calls
    assert ("result_label", True) not in progress.calls


def test_start_collects_errors(tmp_path):
    """start() surfaces per-table failures in the errors section"""
    variables = make_failing_variables(tmp_path, RuntimeError("attach failed"))
    summary = start(variables, None)
    assert summary["tables"]["first"] == {"schema_diff_rows": 0, "data_diff_rows": 0}
    assert "first" in summary["errors"]


def test_start_fail_fast_stops_schema_phase(tmp_path):
    """fail_fast stops after the first failed table; rest is skipped untouched (#103)"""
    variables = make_failing_variables(
        tmp_path, RuntimeError("attach failed"), tables=["first", "second", "third"]
    )
    variables.default_values.checks_customization["fail_fast"] = True
    data_calls: list = []

    def counting_data(table, *_args, **_kwargs):
        data_calls.append(table)
        return ([], [])

    variables.sql_variables.compare_data = counting_data
    progress = FakeProgressWindow()
    summary = start(variables, progress)
    assert list(summary["errors"]) == ["first"]
    assert list(summary["tables"]) == ["first", "second", "third"]
    assert summary["tables"]["first"] == {"schema_diff_rows": 0, "data_diff_rows": None}
    assert summary["tables"]["second"] == {"schema_diff_rows": None, "data_diff_rows": None}
    assert summary["tables"]["third"] == {"schema_diff_rows": None, "data_diff_rows": None}
    assert not data_calls
    schema_labels = [text for name, text in progress.calls if name == "schema_label"]
    assert any("with errors" in text for text in schema_labels)


def test_start_fail_fast_stops_data_phase(tmp_path):
    """fail_fast stops data comparing after the first failed table (#103)"""
    variables = make_variables(tmp_path, (["column_name"], []), tables=["a", "b"])
    variables.default_values.checks_customization["fail_fast"] = True

    def fail_data(_table, *_args, **_kwargs):
        """Simulate a broken data comparison"""
        raise RuntimeError("attach failed")

    variables.sql_variables.compare_data = fail_data
    progress = FakeProgressWindow()
    summary = start(variables, progress)
    assert list(summary["errors"]) == ["a"]
    assert summary["tables"]["a"] == {"schema_diff_rows": 0, "data_diff_rows": 0}
    assert summary["tables"]["b"] == {"schema_diff_rows": 0, "data_diff_rows": None}
    data_labels = [text for name, text in progress.calls if name == "data_label"]
    assert any("with errors" in text for text in data_labels)
    schema_labels = [text for name, text in progress.calls if name == "schema_label"]
    assert schema_labels and all("with errors" not in text for text in schema_labels)


def test_start_writes_csv_when_enabled(tmp_path):
    """export_csv writes a CSV per differing table and a link on the index (#104)"""
    result = (["column_name"], [["value"]])
    variables = make_variables(tmp_path, result)
    variables.default_values.checks_customization["export_csv"] = True
    start(variables, None)
    assert (tmp_path / "first.csv").exists()
    content = (tmp_path / "index.html").read_text(encoding="utf-8")
    assert '<a href="data/first.csv">csv</a>' in content


def test_start_no_csv_when_disabled(tmp_path):
    """Without export_csv no CSV files and no csv links are produced (#104)"""
    variables = make_variables(tmp_path, (["column_name"], [["value"]]))
    start(variables, None)
    assert not (tmp_path / "first.csv").exists()
    content = (tmp_path / "index.html").read_text(encoding="utf-8")
    assert "first.csv" not in content


def test_csv_limit_constant_parsing(tmp_path):
    """csv_max_rows accepts ints and whole-float strings; invalid/0 -> unlimited (#132)"""
    variables = make_variables(tmp_path, (["column_name"], [["value"]]))
    constants = variables.default_values.constants
    constants["csv_max_rows"] = 25
    assert csv_limit(variables) == 25
    constants["csv_max_rows"] = "40"
    assert csv_limit(variables) == 40
    constants["csv_max_rows"] = "abc"
    assert csv_limit(variables) == 0
    constants["csv_max_rows"] = -3
    assert csv_limit(variables) == 0
    # Inherited _as_int edge: int() truncates raw floats/bools without raising,
    # so 1.5 and True silently become limit 1 (string "1.5" would be 0).
    constants["csv_max_rows"] = 1.5
    assert csv_limit(variables) == 1
    constants["csv_max_rows"] = True
    assert csv_limit(variables) == 1


def test_build_index_rows_truncation_flag():
    """csv_truncated fires only when export is on, the limit is positive and
    the full diff exceeds it (issue #132)"""
    rows = build_index_rows(["b", "a"], {"a": 1}, {"b": 5}, {}, CsvOptions(True, 2))
    assert rows[1]["csv_truncated"] is True
    assert rows[0]["csv_truncated"] is False
    unlimited = build_index_rows(["b"], {}, {"b": 5}, {}, CsvOptions(True))
    assert unlimited[0]["csv_truncated"] is False
    no_export = build_index_rows(["b"], {}, {"b": 5}, {}, CsvOptions(False, 2))
    assert no_export[0]["csv_truncated"] is False
    # Within the limit (and with no diff at all) the key must be absent, so
    # summary.json keeps its original shape for untruncated runs.
    below = build_tables_summary(["a"], {"a": 0}, {"a": 2}, CsvOptions(True, 2))
    assert "csv_truncated" not in below["a"]
    empty = build_tables_summary(["a"], {"a": 0}, {"a": 0}, CsvOptions(True, 2))
    assert "csv_truncated" not in empty["a"]


def test_start_csv_truncation_marked_in_summary_and_index(tmp_path):
    """Rows beyond csv_max_rows are cut in the CSV; summary and index carry
    the truncation mark while data_diff_rows keeps the full count (#132)"""
    result = (["column_name"], [["row1"], ["row2"], ["row3"]])
    variables = make_variables(tmp_path, result)
    variables.default_values.checks_customization["export_csv"] = True
    variables.default_values.constants["csv_max_rows"] = 2
    summary = start(variables, None)
    assert summary["tables"]["first"]["csv_truncated"] is True
    assert summary["tables"]["first"]["data_diff_rows"] == 3
    content = (tmp_path / "index.html").read_text(encoding="utf-8")
    assert "(truncated)" in content
    with open(tmp_path / "first.csv", "r", encoding="utf-8-sig", newline="") as file:
        parsed = list(csv.reader(file))
    assert parsed[-1] == ["Truncated: showing first 2 of 3 differing rows"]


def test_start_no_fail_fast_compares_everything(tmp_path):
    """Without fail_fast every table is processed despite errors (old behavior)"""
    variables = make_failing_variables(tmp_path, RuntimeError("attach failed"), tables=["a", "b"])
    summary = start(variables, None)
    assert sorted(summary["errors"]) == ["a", "b"]
    assert summary["tables"]["b"] == {"schema_diff_rows": 0, "data_diff_rows": 0}


def test_start_index_marks_skipped_fail_fast(tmp_path):
    """Index page labels tables not reached because of fail_fast (#103)"""
    variables = make_failing_variables(
        tmp_path, RuntimeError("attach failed"), tables=["first", "second"]
    )
    variables.default_values.checks_customization["fail_fast"] = True
    start(variables, None)
    content = (tmp_path / "index.html").read_text(encoding="utf-8")
    assert "Skipped (not compared)" in content
    assert "Failed" in content


def test_start_cancelled_before_data_phase(tmp_path):
    """Pre-set cancel event skips the data phase entirely without errors (#107)"""
    variables = make_variables(tmp_path, ([], []), tables=["a", "b"])
    variables.cancel_event = threading.Event()
    variables.cancel_event.set()
    summary = start(variables, None)
    assert not summary["errors"]
    assert summary["tables"] == {
        "a": {"schema_diff_rows": 0, "data_diff_rows": None},
        "b": {"schema_diff_rows": 0, "data_diff_rows": None},
    }


def test_start_cancelled_mid_run(tmp_path):
    """Cancel event set during the data loop skips remaining tables (#107)"""
    variables = make_variables(tmp_path, ([], []), tables=["a", "b", "c"])
    data_calls: list = []

    def cancelling_data(table, *_args, **_kwargs):
        data_calls.append(table)
        if table == "b":
            variables.cancel_event.set()
        return ([], [])

    variables.cancel_event = threading.Event()
    variables.sql_variables.compare_data = cancelling_data
    summary = start(variables, None)
    assert data_calls == ["a", "b"]
    assert not summary["errors"]
    assert summary["tables"]["c"] == {"schema_diff_rows": 0, "data_diff_rows": None}
    assert summary["tables"]["a"]["data_diff_rows"] == 0


def test_completed_percent_clamps_and_caps_last():
    """Percent is clamped to 100 with many tables, last table is always 100%"""
    tables = [f"table_{i}" for i in range(150)]
    assert completed_percent(tables, "table_99") == 67
    assert completed_percent(tables, "table_149") == 100


def test_write_summary_creates_json(tmp_path):
    """write_summary dumps the comparing summary next to the reports"""
    variables = SimpleNamespace(
        system_config=SimpleNamespace(
            directories=SimpleNamespace(result_dir=f"{tmp_path}{os.sep}")
        ),
        logger=LOGGER,
    )
    summary = {"tables": {"first": {"schema_diff_rows": 1, "data_diff_rows": 0}}, "errors": {}}

    path = write_summary(variables, summary)

    assert path == f"{tmp_path}{os.sep}summary.json"
    with open(path, encoding="utf-8") as file:
        assert json.load(file) == summary


def test_data_constants_coerced_from_config_strings(tmp_path):
    """comparing_step/table_timeout arrive as config strings and reach the
    engine as ints (issue #110 sqlite-e2e found the raw-string passthrough)"""
    variables = make_variables(tmp_path, ([], []), tables=["a"])
    kwargs_record: dict = {}

    def recording_data(_table, *args, **kwargs):
        kwargs_record.update(kwargs)
        for item in args:
            if hasattr(item, "batch_size"):
                kwargs_record["batch_size"] = item.batch_size
                kwargs_record["timeout_seconds"] = item.timeout_seconds
        return ([], [])

    variables.sql_variables.compare_data = recording_data
    variables.default_values.constants["comparing_step"] = "2"
    variables.default_values.constants["table_timeout"] = "10000"
    summary = start(variables, None)
    assert not summary["errors"]
    assert kwargs_record["batch_size"] == 2
    assert kwargs_record["timeout_seconds"] == 10000 * 60


def test_as_int_accepts_float_strings():
    """_as_int coerces whole float strings and rejects fractional ones (#110 review)"""
    assert _as_int("2") == 2
    assert _as_int("1.0") == 1
    assert _as_int(3) == 3
    assert _as_int(None) is None
    assert _as_int("1.5") is None
    assert _as_int("abc") is None


def test_start_invalid_report_template_aborts(tmp_path):
    """A template that fails validation aborts the run before any comparison (#111)"""
    broken = tmp_path / "broken.html"
    broken.write_text("{% if %}", encoding="utf-8")
    variables = make_variables(tmp_path, (["id"], [(1,)]), tables=["a"])
    variables.default_values.report.template = str(broken)
    summary = start(variables, None)
    assert "syntax" in summary["errors"]["report_template"]
    assert summary["tables"]["a"] == {"schema_diff_rows": None, "data_diff_rows": None}


def test_start_custom_template_used(tmp_path):
    """start() renders per-table reports with the configured custom template (#111)"""
    template_path = tmp_path / "custom.tpl"
    template_path.write_text("MARKER-{{ table }}", encoding="utf-8")
    variables = make_variables(tmp_path, (["id"], [(1,)]), tables=["first"])
    variables.default_values.report.template = str(template_path)
    start(variables, None)
    report = (tmp_path / "first.html").read_text(encoding="utf-8")
    assert report == "MARKER-first"


def test_check_table_metadata_with_kinds(tmp_path):
    """Enabled check toggles switch metadata comparison to the schema kinds path (#129)"""
    variables = make_variables(tmp_path, ([], []))
    variables.default_values.checks_customization["check_indexes"] = True
    variables.sql_variables.compare_table_schema = lambda table, columns, kinds: SchemaDiffResult(
        {
            "columns": (["column_name"], [("x",)]),
            "indexes": (INDEX_COLUMNS, [("i", "NO", "a", 1)]),
        }
    )
    errors: dict = {}
    count = check_table_metadata(PhaseContext(["first"], variables, None), "first", errors)
    assert count == 2
    assert not errors
    assert (tmp_path / "first.html").exists()


def test_start_views_comparison_enabled(tmp_path):
    """check_views compares views at database level and reports them (#129)"""
    variables = make_variables(tmp_path, ([], []))
    variables.default_values.checks_customization["check_views"] = True
    variables.sql_variables.compare_views = lambda: (
        ["VIEW_NAME", "VIEW_DEFINITION"],
        [("v1", "select 1")],
    )
    summary = start(variables, None)
    assert summary["views_diff_rows"] == 1
    assert (tmp_path / "views.html").exists()


def test_start_views_error_recorded(tmp_path):
    """A failing views comparison lands in summary errors instead of crashing (#129)"""
    variables = make_variables(tmp_path, ([], []))
    variables.default_values.checks_customization["check_views"] = True

    def broken_views():
        """Simulates a views comparison failure"""
        raise ValueError("boom")

    variables.sql_variables.compare_views = broken_views
    summary = start(variables, None)
    assert summary["errors"]["views"] == "ValueError: boom"
    assert summary["views_diff_rows"] is None


def test_resolve_workers_defaults_and_clamp(monkeypatch, tmp_path):
    """Invalid workers fall back to 1, valid values are clamped to the
    machine maximum (issue #130)"""
    variables = make_variables(tmp_path, ([], []))
    assert resolve_workers(variables) == 1
    variables.default_values.constants["workers"] = 3
    assert resolve_workers(variables) == 3
    variables.default_values.constants["workers"] = "3"
    assert resolve_workers(variables) == 3
    variables.default_values.constants["workers"] = 0
    assert resolve_workers(variables) == 1
    variables.default_values.constants["workers"] = -2
    assert resolve_workers(variables) == 1
    variables.default_values.constants["workers"] = "abc"
    assert resolve_workers(variables) == 1
    monkeypatch.setattr(start_comparing_module, "max_parallel_workers", lambda: 2)
    variables.default_values.constants["workers"] = 8
    assert resolve_workers(variables) == 2


def test_resolve_workers_warns_on_invalid(tmp_path, caplog):
    """An invalid workers value is ignored with a warning (issue #130)"""
    variables = make_variables(tmp_path, ([], []))
    variables.default_values.constants["workers"] = "soon"
    with caplog.at_level(logging.WARNING):
        assert resolve_workers(variables) == 1
    assert "workers" in caplog.text


def test_parallel_matches_sequential(tmp_path):
    """workers > 1 produces the very same summary as the sequential run (#130)"""
    tables = ["a", "b", "c"]
    sequential = make_variables(tmp_path, (["A"], [("x",)]), tables)
    expected = start(sequential, None)["tables"]
    parallel = make_variables(tmp_path, (["A"], [("x",)]), tables)
    parallel.default_values.constants["workers"] = 4
    actual = start(parallel, None)["tables"]
    assert actual == expected
    assert all(entry["data_diff_rows"] == 1 for entry in actual.values())


def test_parallel_cancel_skips_remaining(tmp_path):
    """A pre-set cancel flag leaves all data rows uncounted in parallel mode (#130)"""
    variables = make_variables(tmp_path, (["A"], [("x",)]), ["a", "b"])
    variables.default_values.constants["workers"] = 2
    variables.cancel_event = threading.Event()
    variables.cancel_event.set()
    summary = start(variables, None)
    assert not summary["errors"]
    assert [entry["data_diff_rows"] for entry in summary["tables"].values()] == [None, None]


def test_parallel_fail_fast_stops_submission(tmp_path):
    """A failing table sets the stop flag; the parallel run still completes (#130)"""
    variables = make_variables(tmp_path, (["A"], [("x",)]), ["a", "b", "c"])

    def flaky_data(table, *_args, **_kwargs):
        """Only table 'a' fails"""
        if table == "a":
            raise RuntimeError("boom")
        return ([], [])

    variables.sql_variables.compare_data = flaky_data
    variables.default_values.checks_customization["fail_fast"] = True
    variables.default_values.constants["workers"] = 2
    summary = start(variables, None)
    assert "a" in summary["errors"]
    assert summary["errors"]["a"].startswith("RuntimeError")
    assert summary["tables"]["a"]["data_diff_rows"] == 0
    for name in ("b", "c"):
        assert summary["tables"][name]["data_diff_rows"] in (0, None)


def test_parallel_progress_counts_monotonically():
    """make_parallel_progress derives the percent from the done counter (#130)"""
    next_percent = make_parallel_progress(4)
    assert [next_percent() for _ in range(3)] == [25, 50, 75]
    assert next_percent() == 100


def test_parallel_progress_thread_safe():
    """Concurrent next_percent calls never lose a count (#130)"""
    next_percent = make_parallel_progress(2000)
    results: list = []
    lock = threading.Lock()

    def worker():
        """Registers 250 finished tables"""
        local = [next_percent() for _ in range(250)]
        with lock:
            results.extend(local)

    threads = [threading.Thread(target=worker) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len(results) == 2000
    assert max(results) <= 100
    assert next_percent() == 100
