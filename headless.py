"""Stores logic for headless comparing"""

import argparse
import getpass
import json
import sys
from pathlib import Path
from xml.etree.ElementTree import Element, SubElement, ElementTree

from configuration.variables import Variables
from helpers.guards import LoggedSuppress
from logic.start_comparing import start, write_summary
from ui_logic import config_serialization
from ui_logic.table_calculation import TableCalculation


def get_args() -> argparse.Namespace:
    """Returns script arguments"""
    parser = argparse.ArgumentParser(description="Console db_comparator")
    parser.add_argument(
        "--config", type=str, help="Path to config (/home/user/Desktop/1.txt)", required=True
    )
    parser.add_argument(
        "--fail-on-diff",
        action="store_true",
        help="Exit with code 2 when differences are found "
        "(exit codes: 0 identical, 2 differences, 1 run failure)",
    )
    parser.add_argument(
        "--export-csv",
        action="store_true",
        help="Write CSV files with differing rows next to the HTML reports",
    )
    parser.add_argument(
        "--ask-password",
        action="store_true",
        help="Prompt for database passwords instead of using config values",
    )
    parser.add_argument(
        "--junit-out",
        type=str,
        default=None,
        metavar="FILE",
        help="Write a JUnit XML report for CI dashboards to FILE",
    )
    return parser.parse_args()


def has_diffs(summary: dict) -> bool:
    """Reports whether the comparison found differences: any table with
    schema or data diff rows, or tables missing on either side.
    Hard-excluded and structure-drift tables are not treated as differences."""
    tables = summary.get("tables") or {}
    if any(row.get("schema_diff_rows") or row.get("data_diff_rows") for row in tables.values()):
        return True
    inventory = summary.get("inventory") or {}
    return bool(inventory.get("missing_in_prod") or inventory.get("missing_in_test"))


def open_file(file_name, sql_variables, logger):
    """Method loads application configuration from file"""
    config_path = Path(file_name)
    if not config_path.is_file():
        logger.warning("Configuration file %s does not exist or is not a regular file", file_name)
        return
    # S8707: canonicalize the path and verify it stays inside the working
    # directory, so a crafted --config value cannot read arbitrary files
    resolved = config_path.resolve()
    if not resolved.is_relative_to(Path.cwd().resolve()):
        logger.warning(
            "Configuration file %s is outside the working directory and is not loaded", file_name
        )
        return
    try:
        with resolved.open("r", encoding="utf-8") as file:
            data = file.read()
            config_serialization.deserialize_config(sql_variables, json.loads(data))
            logger.debug("Configuration from file %s successfully loaded...", file_name)
    except FileNotFoundError as err:
        logger.warning("File not found, or, probably, you just pressed cancel. " "Warn: %s", err)
    except (json.JSONDecodeError, UnicodeDecodeError) as err:
        logger.error(f"Configuration file {file_name} has invalid format: {err}")
    except OSError as err:
        logger.error(f"Configuration file {file_name} could not be read: {err}")


def update_variables(variables) -> None:
    """Wires table-list calculation when both sides have reflected tables"""
    if all([variables.sql_variables.prod.tables, variables.sql_variables.test.tables]):
        table_calculation = TableCalculation(variables)
        variables.sql_variables.tables.all = table_calculation.calculate_table_list()
        table_calculation.calculate_includes_excludes()


def resolve_exit_code(args, summary) -> int:
    """Maps a finished run summary to the process exit code (issue #106):
    1 on any error, 2 on differences with --fail-on-diff, otherwise 0."""
    if summary.get("errors"):
        return 1
    if args.fail_on_diff and has_diffs(summary):
        return 2
    return 0


def _xml_safe(value) -> str:
    """Strips control characters ElementTree cannot put into well-formed
    XML, so the report stays parseable for CI systems (issue #134)"""
    return "".join(char for char in str(value) if char in "\t\n\r" or ord(char) >= 0x20)


def _table_testcase(table, counts, errors, kind, key):
    """Builds one table testcase: failure on differences or a per-table
    error, skipped when the check did not run (issue #134).
    The summary errors do not distinguish which check failed, so a
    per-table error fails both the schema and the data testcase."""
    case = Element("testcase", {"name": kind, "classname": f"db_comparator.{_xml_safe(table)}"})
    if table in errors:
        SubElement(case, "failure", {"message": _xml_safe(errors[table])})
    elif counts.get(key) is None:
        SubElement(case, "skipped")
    elif counts.get(key):
        SubElement(
            case, "failure", {"message": f"{kind} check failed: {counts[key]} differing rows"}
        )
    return case


def _leftover_suite(root, tables, errors):
    """Adds one `db_comparator` testsuite with a failed testcase per error
    that is not bound to a compared table (run-level failures, issue #134).
    Returns the (tests, failures) contributed to the totals."""
    leftover = {name: message for name, message in errors.items() if name not in tables}
    if not leftover:
        return 0, 0
    suite = SubElement(
        root,
        "testsuite",
        {"name": "db_comparator", "tests": str(len(leftover)), "failures": str(len(leftover))},
    )
    for name in sorted(leftover):
        case = SubElement(suite, "testcase", {"name": _xml_safe(name)})
        SubElement(case, "failure", {"message": _xml_safe(leftover[name])})
    return len(leftover), len(leftover)


def _inventory_suite(root, summary):
    """Adds a `db_comparator.inventory` testsuite when the summary carries
    the inventory: each missing-tables list becomes a testcase that fails
    on the tables absent on one side (issue #134). Returns the
    (tests, failures) contributed to the totals."""
    inventory = summary.get("inventory")
    if not inventory:
        return 0, 0
    suite = SubElement(
        root,
        "testsuite",
        {"name": "db_comparator.inventory", "tests": "2", "failures": "0"},
    )
    failures = 0
    for kind in ("missing_in_prod", "missing_in_test"):
        missing = inventory.get(kind) or []
        case = SubElement(suite, "testcase", {"name": kind, "classname": "db_comparator.inventory"})
        if missing:
            failures += 1
            SubElement(
                case,
                "failure",
                {"message": _xml_safe(f"Tables {kind.replace('_', ' ')}: {', '.join(missing)}")},
            )
    suite.set("failures", str(failures))
    return 2, failures


def _append_table_suites(root, tables, errors) -> tuple[int, int]:
    """Adds one testsuite per compared table; returns (tests, failures) totals"""
    total_tests = total_failures = 0
    for table in sorted(tables):
        counts = tables.get(table) or {}
        cases = [
            _table_testcase(table, counts, errors, kind, key)
            for kind, key in (("schema", "schema_diff_rows"), ("data", "data_diff_rows"))
        ]
        failures = sum(1 for case in cases if case.find("failure") is not None)
        suite = SubElement(
            root,
            "testsuite",
            {"name": _xml_safe(table), "tests": str(len(cases)), "failures": str(failures)},
        )
        for case in cases:
            suite.append(case)
        total_tests += len(cases)
        total_failures += failures
    return total_tests, total_failures


def write_junit_report(summary, junit_path, logger) -> None:
    """Writes a JUnit XML report for CI dashboards (issue #134).

    Every compared table becomes a testsuite with two testcases (schema,
    data): differences and per-table errors are reported as failures,
    checks that did not run as skipped. Missing-table inventories and
    errors not bound to a table (connection, configuration, per-table
    errors for tables that never entered the summary) become failures of
    `db_comparator.inventory` and `db_comparator` suites. A write failure
    is logged and does not affect the run."""
    if not junit_path:
        if junit_path == "":
            logger.warning("Empty --junit-out path, JUnit XML report is not written")
        return
    tables = summary.get("tables") or {}
    errors = summary.get("errors") or {}
    root = Element("testsuites", {"name": "db_comparator"})
    total_tests, total_failures = _append_table_suites(root, tables, errors)
    suite_tests, suite_failures = _leftover_suite(root, tables, errors)
    total_tests += suite_tests
    total_failures += suite_failures
    suite_tests, suite_failures = _inventory_suite(root, summary)
    total_tests += suite_tests
    total_failures += suite_failures
    root.set("tests", str(total_tests))
    root.set("failures", str(total_failures))
    try:
        ElementTree(root).write(junit_path, encoding="utf-8", xml_declaration=True)
        logger.info("JUnit XML report saved to %s", junit_path)
    except OSError as err:
        logger.error("Could not write JUnit XML report %s: %s", junit_path, err)


def main() -> int:
    """Runs headless comparing: loads config, checks connections and starts.
    Returns process exit code: 0 when the run succeeded (identical databases,
    or differences without --fail-on-diff), 2 when --fail-on-diff is set and
    differences were found, 1 on failure.
    Every failure after configuration load writes summary.json with non-empty
    errors, so a failed run is always machine-readable."""
    args = get_args()
    try:
        common_variables = Variables()
    except RuntimeError as err:
        print(f"Could not create result directories: {err}", file=sys.stderr)
        return 1
    console_logger = common_variables.system_config.logger

    def persist(summary_to_store) -> None:
        """Writes summary.json and, when requested, the JUnit XML
        report (issue #134)"""
        write_summary(common_variables, summary_to_store)
        write_junit_report(summary_to_store, args.junit_out, console_logger)

    open_file(args.config, common_variables, console_logger)
    if args.export_csv:
        common_variables.default_values.checks_customization.update({"export_csv": True})
    if args.ask_password:
        prod_password = getpass.getpass("Prod database password: ")
        test_password = getpass.getpass("Test database password: ")
        if prod_password:
            common_variables.sql_variables.prod.credentials.password = prod_password
        if test_password:
            common_variables.sql_variables.test.credentials.password = test_password
    guard = LoggedSuppress(
        console_logger, "Connection check failed, comparing aborted...", Exception
    )
    with guard:
        common_variables.sql_variables.prod.warming_up()
        common_variables.sql_variables.test.warming_up()
    if guard.failed():
        persist(
            {"tables": {}, "errors": {"connection": guard.error_text()}},
        )
        return 1
    update_variables(common_variables)
    compare_list = common_variables.sql_variables.tables.get_compare()
    if not compare_list:
        message = (
            "No tables to compare found between databases, "
            "check connection settings and included/excluded lists..."
        )
        console_logger.error(message)
        persist({"tables": {}, "errors": {"compare_list": message}})
        return 1
    if not common_variables.sql_variables.tables.all:
        message = (
            "Tables reflection returned no tables while the comparing list is not empty, "
            "comparing aborted..."
        )
        console_logger.error(message)
        persist({"tables": {}, "errors": {"reflection": message}})
        return 1
    summary = start(common_variables)
    persist(summary)
    if summary.get("errors"):
        console_logger.error(
            "Comparing finished with errors for tables: %s", ", ".join(sorted(summary["errors"]))
        )
    exit_code = resolve_exit_code(args, summary)
    if exit_code == 2:
        console_logger.warning("Differences found, exiting with code 2 (--fail-on-diff)")
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
