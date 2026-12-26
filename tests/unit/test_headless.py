"""Module contains tests for headless.py summary writing and exit codes"""

import json
import logging
import os
import pathlib
import sys
from types import SimpleNamespace

import headless

LOGGER = logging.getLogger("test_headless")


def make_variables(result_dir, prod_warming_up=None):
    """Builds variables mock with successful warming_up by default"""
    return SimpleNamespace(
        logger=LOGGER,
        default_values=SimpleNamespace(checks_customization={}),
        sql_variables=SimpleNamespace(
            prod=SimpleNamespace(
                warming_up=prod_warming_up or (lambda: None),
                tables={},
                credentials=SimpleNamespace(password="cfg-prod"),
            ),
            test=SimpleNamespace(
                warming_up=lambda: None,
                tables={},
                credentials=SimpleNamespace(password="cfg-test"),
            ),
            tables=SimpleNamespace(get_compare=lambda: ["first"], all={"first": ["one"]}),
        ),
        system_config=SimpleNamespace(
            logger=LOGGER, directories=SimpleNamespace(result_dir=f"{result_dir}{os.sep}")
        ),
    )


def run_main(tmp_path, monkeypatch, variables, summary=None, extra_args=None):
    """Runs headless.main() with patched environment, returns exit code"""
    config_path = tmp_path / "config.json"
    config_path.write_text("{}", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(headless, "Variables", lambda: variables)
    monkeypatch.setattr(
        headless, "start", lambda variables_: summary or {"tables": {}, "errors": {}}
    )
    monkeypatch.setattr(
        sys, "argv", ["headless.py", "--config", str(config_path), *(extra_args or [])]
    )
    return headless.main()


def test_main_writes_summary(tmp_path, monkeypatch):
    """main() writes summary.json into result directory and exits 0"""
    result_dir = tmp_path / "results"
    result_dir.mkdir()
    variables = make_variables(result_dir)
    summary = {"tables": {"first": {"schema_diff_rows": 0, "data_diff_rows": 1}}, "errors": {}}
    assert run_main(tmp_path, monkeypatch, variables, summary) == 0
    written = json.loads((result_dir / "summary.json").read_text(encoding="utf-8"))
    assert written == summary


def test_main_ask_password_prompts(tmp_path, monkeypatch):
    """--ask-password overwrites config passwords with prompted values;
    an empty prompt keeps the configured value (issue #108)"""
    variables = make_variables(tmp_path)
    prompts = iter(["p1", ""])
    monkeypatch.setattr("getpass.getpass", lambda _prompt: next(prompts))
    assert run_main(tmp_path, monkeypatch, variables, extra_args=["--ask-password"]) == 0
    assert variables.sql_variables.prod.credentials.password == "p1"
    assert variables.sql_variables.test.credentials.password == "cfg-test"


def test_main_fails_when_variables_creation_fails(tmp_path, monkeypatch):
    """main() returns 1 when Variables() cannot create result directories (U13)"""

    def broken_variables():
        raise RuntimeError("Could not create directory")

    config_path = tmp_path / "config.json"
    config_path.write_text("{}", encoding="utf-8")
    monkeypatch.setattr(headless, "Variables", broken_variables)
    monkeypatch.setattr(sys, "argv", ["headless.py", "--config", str(config_path)])
    assert headless.main() == 1


def test_main_fails_when_comparison_errors(tmp_path, monkeypatch):
    """main() returns 1 when start() reports per-table errors, summary still written"""
    result_dir = tmp_path / "results"
    result_dir.mkdir()
    variables = make_variables(result_dir)
    summary = {
        "tables": {"first": {"schema_diff_rows": 0, "data_diff_rows": 0}},
        "errors": {"first": "duckdb.Error: attach failed"},
    }
    assert run_main(tmp_path, monkeypatch, variables, summary) == 1
    written = json.loads((result_dir / "summary.json").read_text(encoding="utf-8"))
    assert written == summary


def test_main_fails_when_connection_fails(tmp_path, monkeypatch):
    """main() returns 1 and writes summary with non-empty errors when warming_up raises"""

    def broken():
        raise ConnectionError("no database")

    variables = make_variables(tmp_path, prod_warming_up=broken)
    assert run_main(tmp_path, monkeypatch, variables) == 1
    written = json.loads((tmp_path / "summary.json").read_text(encoding="utf-8"))
    assert written["errors"]
    assert written["tables"] == {}


def test_main_fail_on_diff_exits_two(tmp_path, monkeypatch):
    """--fail-on-diff turns differences into exit code 2, summary still written (#106)"""
    result_dir = tmp_path / "results"
    result_dir.mkdir()
    variables = make_variables(result_dir)
    summary = {"tables": {"first": {"schema_diff_rows": 0, "data_diff_rows": 1}}, "errors": {}}
    assert run_main(tmp_path, monkeypatch, variables, summary, ["--fail-on-diff"]) == 2
    written = json.loads((result_dir / "summary.json").read_text(encoding="utf-8"))
    assert written == summary


def test_main_fail_on_diff_clean_run_exits_zero(tmp_path, monkeypatch):
    """--fail-on-diff keeps exit 0 for identical databases"""
    result_dir = tmp_path / "results"
    result_dir.mkdir()
    variables = make_variables(result_dir)
    summary = {"tables": {"first": {"schema_diff_rows": 0, "data_diff_rows": 0}}, "errors": {}}
    assert run_main(tmp_path, monkeypatch, variables, summary, ["--fail-on-diff"]) == 0


def test_main_fail_on_diff_missing_tables_exits_two(tmp_path, monkeypatch):
    """--fail-on-diff counts tables missing on either side as differences (#106)"""
    result_dir = tmp_path / "results"
    result_dir.mkdir()
    variables = make_variables(result_dir)
    summary = {
        "tables": {"first": {"schema_diff_rows": 0, "data_diff_rows": 0}},
        "errors": {},
        "inventory": {"missing_in_prod": ["extra"], "missing_in_test": []},
    }
    assert run_main(tmp_path, monkeypatch, variables, summary, ["--fail-on-diff"]) == 2


def test_main_fail_on_diff_errors_take_precedence(tmp_path, monkeypatch):
    """Run errors exit 1 even with --fail-on-diff and differences present"""
    result_dir = tmp_path / "results"
    result_dir.mkdir()
    variables = make_variables(result_dir)
    summary = {
        "tables": {"first": {"schema_diff_rows": 0, "data_diff_rows": 1}},
        "errors": {"second": "duckdb.Error: attach failed"},
    }
    assert run_main(tmp_path, monkeypatch, variables, summary, ["--fail-on-diff"]) == 1


def test_main_export_csv_sets_option(tmp_path, monkeypatch):
    """--export-csv enables the export_csv option for the run (#104)"""
    result_dir = tmp_path / "results"
    result_dir.mkdir()
    variables = make_variables(result_dir)
    assert run_main(tmp_path, monkeypatch, variables, extra_args=["--export-csv"]) == 0
    assert variables.default_values.checks_customization == {"export_csv": True}


def test_has_diffs_matrix():
    """has_diffs treats nonzero counts and missing tables as differences"""
    assert not headless.has_diffs({"tables": {}, "errors": {}})
    assert not headless.has_diffs(
        {"tables": {"t": {"schema_diff_rows": 0, "data_diff_rows": 0}}, "errors": {}}
    )
    assert headless.has_diffs(
        {"tables": {"t": {"schema_diff_rows": 0, "data_diff_rows": 3}}, "errors": {}}
    )
    assert headless.has_diffs(
        {"tables": {"t": {"schema_diff_rows": 2, "data_diff_rows": 0}}, "errors": {}}
    )
    assert not headless.has_diffs(
        {"tables": {"t": {"schema_diff_rows": None, "data_diff_rows": 0}}, "errors": {}}
    )
    assert headless.has_diffs(
        {
            "tables": {"t": {"schema_diff_rows": 0, "data_diff_rows": 0}},
            "errors": {},
            "inventory": {"missing_in_prod": [], "missing_in_test": ["ghost"]},
        }
    )
    assert not headless.has_diffs(
        {
            "tables": {"t": {"schema_diff_rows": 0, "data_diff_rows": 0}},
            "errors": {},
            "inventory": {
                "missing_in_prod": [],
                "missing_in_test": [],
                "skipped_with_reason": {"t": "reason"},
                "structure_drift": {"t": "reason"},
            },
        }
    )


def test_main_fails_on_empty_table_list(tmp_path, monkeypatch):
    """main() returns 1 and writes summary with non-empty errors on empty compare list"""
    variables = make_variables(tmp_path)
    variables.sql_variables.tables.get_compare = lambda: []
    assert run_main(tmp_path, monkeypatch, variables) == 1
    written = json.loads((tmp_path / "summary.json").read_text(encoding="utf-8"))
    assert written["errors"].get("compare_list")
    assert written["tables"] == {}


def test_main_fails_when_reflection_empty(tmp_path, monkeypatch):
    """main() returns 1 and writes summary with non-empty errors when reflection is empty (E10)"""
    variables = make_variables(tmp_path)
    variables.sql_variables.tables.all = {}
    assert run_main(tmp_path, monkeypatch, variables) == 1
    written = json.loads((tmp_path / "summary.json").read_text(encoding="utf-8"))
    assert written["errors"]
    assert written["tables"] == {}


def test_update_variables_runs_table_calculation(tmp_path, monkeypatch):
    """update_variables wires TableCalculation when both sides have tables"""
    calls = []

    class FakeTableCalculation:
        """Records TableCalculation call order"""

        def __init__(self, _variables):
            """Records init call"""
            calls.append("init")

        def calculate_table_list(self):
            """Records calculate_table_list call"""
            calls.append("calculate_table_list")
            return {"t1": []}

        def calculate_includes_excludes(self):
            """Records calculate_includes_excludes call"""
            calls.append("calculate_includes_excludes")

    monkeypatch.setattr(headless, "TableCalculation", FakeTableCalculation)
    variables = make_variables(tmp_path)
    variables.sql_variables.prod.tables = {"t1": []}
    variables.sql_variables.test.tables = {"t1": []}
    get_compare_calls = []
    variables.sql_variables.tables.get_compare = lambda: get_compare_calls.append("get_compare")

    headless.update_variables(variables)

    assert variables.sql_variables.tables.all == {"t1": []}
    assert calls == ["init", "calculate_table_list", "calculate_includes_excludes"]
    assert not get_compare_calls  # get_compare is main()'s job, after filters are applied


def test_update_variables_skipped_without_tables(tmp_path, monkeypatch):
    """update_variables does nothing when one side has no tables"""

    def must_not_be_created(*args, **kwargs):
        raise AssertionError("TableCalculation must not be created")

    monkeypatch.setattr(headless, "TableCalculation", must_not_be_created)
    variables = make_variables(tmp_path)

    headless.update_variables(variables)


def test_open_file_missing_file_logs_warning(tmp_path, caplog):
    """Missing config file is a warning, not a crash"""
    with caplog.at_level(logging.WARNING):
        headless.open_file(str(tmp_path / "missing.json"), SimpleNamespace(), LOGGER)
    assert "does not exist or is not a regular file" in caplog.text


def test_open_file_invalid_json_logs_error(tmp_path, caplog, monkeypatch):
    """Broken JSON is an error, config silently not loaded"""
    bad_config = tmp_path / "bad.json"
    bad_config.write_text("{oops", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    with caplog.at_level(logging.ERROR):
        headless.open_file(str(bad_config), SimpleNamespace(), LOGGER)
    assert "invalid format" in caplog.text


def test_open_file_directory_logs_warning(tmp_path, caplog):
    """Directory path is not a regular file: warning, not a crash"""
    with caplog.at_level(logging.WARNING):
        headless.open_file(str(tmp_path), SimpleNamespace(), LOGGER)
    assert "does not exist or is not a regular file" in caplog.text


def test_open_file_outside_workdir_is_rejected(tmp_path, monkeypatch, caplog):
    """Config path outside the working directory is rejected (S8707)"""
    workdir = tmp_path / "work"
    workdir.mkdir()
    outside = tmp_path / "outside.json"
    outside.write_text("{}", encoding="utf-8")
    monkeypatch.chdir(workdir)
    with caplog.at_level(logging.WARNING):
        headless.open_file(str(outside), SimpleNamespace(), LOGGER)
    assert "outside the working directory" in caplog.text


def test_open_file_read_error_logs_error(tmp_path, monkeypatch, caplog):
    """OSError while reading an existing file is an error, not a crash"""
    existing = tmp_path / "config.json"
    existing.write_text("{}", encoding="utf-8")
    monkeypatch.chdir(tmp_path)

    def unreadable(self, *args, **kwargs):
        """Imitates unreadable file"""
        raise OSError("permission denied")

    monkeypatch.setattr(pathlib.Path, "open", unreadable)
    with caplog.at_level(logging.ERROR):
        headless.open_file(str(existing), SimpleNamespace(), LOGGER)
    assert "could not be read" in caplog.text
