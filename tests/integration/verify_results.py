"""Verifies headless run summary against expected results.

Usage:
    python3 verify_results.py \
        --expected tests/resources/expected/integration_tests_summary.json \
        --results-dir it-results

Finds the newest summary.json inside the results directory (one run = one
timestamped subdirectory written by headless), compares it with the expected
file and exits non-zero, printing every mismatch.
"""

import argparse
import json
import sys
from pathlib import Path


def find_latest_summary(results_dir: Path) -> Path:
    """Returns path to the newest summary.json among run subdirectories"""
    candidates = sorted(results_dir.glob("*/summary.json"), key=lambda path: path.stat().st_mtime)
    if not candidates:
        raise FileNotFoundError(f"No summary.json found under {results_dir}")
    return candidates[-1]


def compare_results(expected, actual) -> list:
    """Returns list of mismatch descriptions, empty list means results match"""
    mismatches = []
    expected_tables = expected.get("tables", {})
    actual_tables = actual.get("tables", {})
    missing = sorted(set(expected_tables) - set(actual_tables))
    extra = sorted(set(actual_tables) - set(expected_tables))
    if missing:
        mismatches.append(f"Tables missing from summary: {missing}")
    if extra:
        mismatches.append(f"Unexpected tables in summary: {extra}")
    for table, expected_values in expected_tables.items():
        actual_values = actual_tables.get(table, {})
        for key, expected_value in expected_values.items():
            actual_value = actual_values.get(key)
            if actual_value != expected_value:
                mismatches.append(
                    f"{table}.{key}: expected {expected_value!r}, " f"got {actual_value!r}"
                )
    for table, error in sorted(actual.get("errors", {}).items()):
        mismatches.append(f"{table}: comparison error: {error}")
    return mismatches


def main() -> int:
    """Runs verification, returns process exit code: 0 on match, 1 on failure"""
    parser = argparse.ArgumentParser(description="Verify headless run results")
    parser.add_argument("--expected", required=True, help="Path to expected results json file")
    parser.add_argument(
        "--results-dir", required=True, help="Directory containing timestamped run subdirectories"
    )
    args = parser.parse_args()
    try:
        summary_path = find_latest_summary(Path(args.results_dir))
    except FileNotFoundError as err:
        print(f"FAIL: {err}")
        return 1
    with open(args.expected, encoding="utf-8") as file:
        expected = json.load(file)
    with open(summary_path, encoding="utf-8") as file:
        actual = json.load(file)
    print(f"Verifying {summary_path} against {args.expected}")
    mismatches = compare_results(expected, actual)
    if mismatches:
        for mismatch in mismatches:
            print(f"MISMATCH: {mismatch}")
        print(f"Verification failed: {len(mismatches)} mismatch(es)")
        return 1
    print("Verification passed: results match expected values")
    return 0


if __name__ == "__main__":
    sys.exit(main())
