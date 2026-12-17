"""Stores logic for headless comparing"""

import argparse
import json
import sys
from pathlib import Path

from configuration.variables import Variables
from logic.start_comparing import start, write_summary
from ui_logic import config_serialization
from ui_logic.table_calculation import TableCalculation


def get_args() -> argparse.Namespace:
    """Returns script arguments"""
    parser = argparse.ArgumentParser(description="Console db_comparator")
    parser.add_argument(
        "--config", type=str, help="Path to config (/home/user/Desktop/1.txt)", required=True
    )
    return parser.parse_args()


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
        with config_path.open("r", encoding="utf-8") as file:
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


def main() -> int:
    """Runs headless comparing: loads config, checks connections and starts.
    Returns process exit code: 0 on success, 1 on failure.
    Every failure after configuration load writes summary.json with non-empty
    errors, so a failed run is always machine-readable."""
    args = get_args()
    try:
        common_variables = Variables()
    except RuntimeError as err:
        print(f"Could not create result directories: {err}", file=sys.stderr)
        return 1
    console_logger = common_variables.system_config.logger
    open_file(args.config, common_variables, console_logger)
    try:
        common_variables.sql_variables.prod.warming_up()
        common_variables.sql_variables.test.warming_up()
    except Exception as err:  # pylint: disable=broad-exception-caught
        console_logger.exception("Connection check failed, comparing aborted...")
        write_summary(
            common_variables,
            {"tables": {}, "errors": {"connection": f"{type(err).__name__}: {err}"}},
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
        write_summary(common_variables, {"tables": {}, "errors": {"compare_list": message}})
        return 1
    if not common_variables.sql_variables.tables.all:
        message = (
            "Tables reflection returned no tables while the comparing list is not empty, "
            "comparing aborted..."
        )
        console_logger.error(message)
        write_summary(common_variables, {"tables": {}, "errors": {"reflection": message}})
        return 1
    summary = start(common_variables)
    write_summary(common_variables, summary)
    if summary.get("errors"):
        console_logger.error(
            "Comparing finished with errors for tables: %s", ", ".join(sorted(summary["errors"]))
        )
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
