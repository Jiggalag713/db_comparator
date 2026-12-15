"""Module contains tests for tests/integration/verify_results.py"""

import importlib.util
import json
import logging
import os
import sys
from pathlib import Path

import pytest

LOGGER = logging.getLogger("test_verify_results")


def load_verify_results():
    """Loads verify_results module from tests/integration by path"""
    path = Path(__file__).parents[1] / "integration" / "verify_results.py"
    spec = importlib.util.spec_from_file_location("verify_results", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


verify_results = load_verify_results()

EXPECTED = {"tables": {"first": {"schema_diff_rows": 0, "data_diff_rows": 1}}}


def test_compare_results_match():
    """Identical summaries produce no mismatches"""
    actual = {"tables": {"first": {"schema_diff_rows": 0, "data_diff_rows": 1}}}
    assert verify_results.compare_results(EXPECTED, actual) == []


def test_compare_results_value_mismatch():
    """Different diff counts are reported"""
    actual = {"tables": {"first": {"schema_diff_rows": 0, "data_diff_rows": 3}}}
    mismatches = verify_results.compare_results(EXPECTED, actual)
    assert len(mismatches) == 1
    assert "first.data_diff_rows" in mismatches[0]


def test_compare_results_errors_reported():
    """Comparison errors recorded in the summary fail verification (C1)"""
    actual = {
        "tables": {"first": {"schema_diff_rows": 0, "data_diff_rows": 1}},
        "errors": {"second": "duckdb.Error: attach failed"},
    }
    mismatches = verify_results.compare_results(EXPECTED, actual)
    assert mismatches == ["second: comparison error: duckdb.Error: attach failed"]


def test_compare_results_missing_and_extra_tables():
    """Missing and unexpected tables are reported"""
    actual = {"tables": {"other": {"schema_diff_rows": 0, "data_diff_rows": 1}}}
    mismatches = verify_results.compare_results(EXPECTED, actual)
    assert any("missing" in mismatch for mismatch in mismatches)
    assert any("Unexpected" in mismatch for mismatch in mismatches)


def test_find_latest_summary(tmp_path):
    """Newest run directory wins"""
    old_dir = tmp_path / "2026-01-01_00-00-00"
    new_dir = tmp_path / "2026-01-02_00-00-00"
    old_dir.mkdir()
    new_dir.mkdir()
    (old_dir / "summary.json").write_text("{}", encoding="utf-8")
    (new_dir / "summary.json").write_text("{}", encoding="utf-8")
    os.utime(old_dir / "summary.json", (1000, 1000))
    os.utime(new_dir / "summary.json", (2000, 2000))
    assert verify_results.find_latest_summary(tmp_path) == new_dir / "summary.json"


def test_find_latest_summary_missing(tmp_path):
    """Empty results directory raises FileNotFoundError"""
    with pytest.raises(FileNotFoundError):
        verify_results.find_latest_summary(tmp_path)


def test_main_pass(tmp_path, monkeypatch, capsys):
    """main() returns 0 and passes when summary matches expected file"""
    run_dir = tmp_path / "2026-01-01_00-00-00"
    run_dir.mkdir()
    (run_dir / "summary.json").write_text(json.dumps(EXPECTED), encoding="utf-8")
    expected_path = tmp_path / "expected.json"
    expected_path.write_text(json.dumps(EXPECTED), encoding="utf-8")
    monkeypatch.setattr(
        sys,
        "argv",
        ["verify_results.py", "--expected", str(expected_path), "--results-dir", str(tmp_path)],
    )
    assert verify_results.main() == 0
    assert "Verification passed" in capsys.readouterr().out


def test_main_fail_on_mismatch(tmp_path, monkeypatch, capsys):
    """main() returns 1 and lists mismatch when summary differs"""
    actual = {"tables": {"first": {"schema_diff_rows": 5, "data_diff_rows": 1}}}
    run_dir = tmp_path / "2026-01-01_00-00-00"
    run_dir.mkdir()
    (run_dir / "summary.json").write_text(json.dumps(actual), encoding="utf-8")
    expected_path = tmp_path / "expected.json"
    expected_path.write_text(json.dumps(EXPECTED), encoding="utf-8")
    monkeypatch.setattr(
        sys,
        "argv",
        ["verify_results.py", "--expected", str(expected_path), "--results-dir", str(tmp_path)],
    )
    assert verify_results.main() == 1
    assert "MISMATCH" in capsys.readouterr().out


def test_main_fail_without_summary(tmp_path, monkeypatch, capsys):
    """main() returns 1 when no summary exists in results directory"""
    expected_path = tmp_path / "expected.json"
    expected_path.write_text(json.dumps(EXPECTED), encoding="utf-8")
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "verify_results.py",
            "--expected",
            str(expected_path),
            "--results-dir",
            str(tmp_path / "empty"),
        ],
    )
    assert verify_results.main() == 1
    assert "FAIL" in capsys.readouterr().out
