"""Module contains tests for start_comparing"""

import json
import logging
import os
import threading
from datetime import timedelta
from types import SimpleNamespace

from helpers.schema_objects import INDEX_COLUMNS, SchemaDiffResult
from logic.start_comparing import (
    _as_int,
    build_index_rows,
    check_table_data,
    check_table_metadata,
    check_tables_data,
    check_tables_metadata,
    completed_percent,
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
            selected_schema_columns=["column_name"],
            checks_customization={"check_schema": True, "fail_fast": False, "export_csv": False},
            keys={},
            constants={"comparing_step": None, "table_timeout": None},
        ),
        sql_variables=SimpleNamespace(
            logger=LOGGER,
            tables=SimpleNamespace(
                get_compare=lambda: tables if tables is not None else ["first"],
                missing_in_prod=[],
                missing_in_test=[],
                hard_excluded={},
                structure_drift={},
            ),
            columns=SimpleNamespace(excluded=[]),
            compare_table_metadata=lambda table, columns: result,
            compare_data=lambda table, excluded_columns=None, **_kwargs: result,
        ),
        system_config=SimpleNamespace(
            directories=SimpleNamespace(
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
    check_table_metadata("first", ["first"], variables, progress, errors)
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
    check_table_data("first", ["first"], variables, progress, errors)
    assert (tmp_path / "first.html").exists()
    assert ("data_progress", 100) in progress.calls
    assert ("result_label", True) in progress.calls
    assert not errors


def test_check_table_data_captures_failure(tmp_path):
    """A failing comparison is recorded as an error instead of aborting the run"""
    variables = make_failing_variables(tmp_path, RuntimeError("boom"))
    progress = FakeProgressWindow()
    errors: dict = {}
    count = check_table_data("first", ["first"], variables, progress, errors)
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
    count = check_table_metadata("first", ["first"], variables, progress, errors)
    assert count == 0
    assert "first" in errors
    assert not (tmp_path / "first.html").exists()


def test_check_table_data_no_diff(tmp_path):
    """check_table_data does not write file when tables are equal"""
    variables = make_variables(tmp_path, ([], []))
    progress = FakeProgressWindow()
    check_table_data("first", ["first"], variables, progress, {})
    assert not (tmp_path / "first.html").exists()
    assert ("result_label", True) not in progress.calls


def test_check_table_metadata_no_diff(tmp_path):
    """check_table_metadata does not write file when schemas are equal"""
    variables = make_variables(tmp_path, ([], []))
    progress = FakeProgressWindow()
    check_table_metadata("first", ["first"], variables, progress, {})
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
    variables.sql_variables.tables.missing_in_prod = ["only_on_test_side"]
    variables.sql_variables.tables.missing_in_test = ["only_on_prod_side"]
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
    variables.sql_variables.tables.missing_in_prod = ["ghost"]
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

    def counting_data(table, _excluded_columns=None, **_kwargs):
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

    def fail_data(_table, _excluded_columns=None, **_kwargs):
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

    def cancelling_data(table, _excluded_columns=None, **_kwargs):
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

    def recording_data(_table, _excluded_columns=None, **kwargs):
        kwargs_record.update(kwargs)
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
    variables.default_values.report_template = str(broken)
    summary = start(variables, None)
    assert "syntax" in summary["errors"]["report_template"]
    assert summary["tables"]["a"] == {"schema_diff_rows": None, "data_diff_rows": None}


def test_start_custom_template_used(tmp_path):
    """start() renders per-table reports with the configured custom template (#111)"""
    template_path = tmp_path / "custom.tpl"
    template_path.write_text("MARKER-{{ table }}", encoding="utf-8")
    variables = make_variables(tmp_path, (["id"], [(1,)]), tables=["first"])
    variables.default_values.report_template = str(template_path)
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
    count = check_table_metadata("first", ["first"], variables, None, errors)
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
