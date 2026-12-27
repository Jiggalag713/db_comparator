"""Stores logic for comparing"""

import json
import logging

from datetime import datetime, timedelta, timezone
from urllib.parse import quote

from helpers.helper import (
    load_report_template,
    safe_file_stem,
    write_index_report,
    write_inventory_report,
    write_table_csv,
    write_to_file,
)


def write_summary(variables, summary) -> str:
    """Saves comparing summary to the result directory, returns its path.
    Used by both headless and UI modes (issue #52 unification)"""
    summary_path = f"{variables.system_config.directories.result_dir}summary.json"
    with open(summary_path, "w", encoding="utf-8") as file:
        json.dump(summary, file, indent=2)
    variables.logger.info("Comparing summary saved to %s", summary_path)
    return summary_path


def build_inventory(tables_store) -> dict:
    """Builds the table composition section of the summary (issue #101):
    missing_in_prod/missing_in_test — tables absent on one side,
    skipped_with_reason — hard-excluded because of different structures,
    structure_drift — explicitly included tables with different structures
    (they stay in comparing by user request but are reported)."""
    return {
        "missing_in_prod": sorted(tables_store.missing_in_prod),
        "missing_in_test": sorted(tables_store.missing_in_test),
        "skipped_with_reason": dict(sorted(tables_store.hard_excluded.items())),
        "structure_drift": dict(sorted(tables_store.structure_drift.items())),
    }


def publish_inventory_link(progress_window, inventory_report) -> None:
    """Publishes the inventory report link to the dedicated GUI label so it
    never displaces the per-table result links"""
    report_uri = quote(str(inventory_report).replace("\\", "/"))
    link = f'<a href="file:///{report_uri}">{inventory_report}</a>'
    progress_window.set_inventory_label(f" Table inventory wrote to {link}", True)


def table_status(schema_count, data_count, error) -> str:
    """Human-readable per-table status for the index page (issue #102).

    schema_count is None when schema checking is disabled: such tables get
    data-only wording instead of claiming full identity. data_count is None
    (with no error) means the table was never compared: either fail_fast
    stopped the run after an earlier failure or the user cancelled the run
    from the progress window."""
    if error is not None:
        return "Failed"
    if data_count is None:
        return "Skipped (not compared)"
    if schema_count:
        return "Schema and data differ" if data_count else "Schema differs"
    if data_count:
        return "Data differs"
    if schema_count is None:
        return "Data identical (schema not checked)"
    return "Identical"


def build_index_rows(tables, schema_counts, data_counts, errors, export_csv=False) -> list:
    """Builds per-table index entries with statuses and relative report links.

    A report link is emitted only when the corresponding diff was written
    (write_to_file stores the report exactly when rows differ). The CSV link
    is added when the export is enabled and data rows differ (issue #104)."""
    rows: list = []
    for table in sorted(tables):
        schema_count = schema_counts.get(table)
        data_count = data_counts.get(table)
        rows.append(
            {
                "table": table,
                "status": table_status(schema_count, data_count, errors.get(table)),
                "schema_diff_rows": schema_count,
                "data_diff_rows": data_count,
                "schema_link": (
                    f"metadata/{quote(safe_file_stem(table))}.html" if schema_count else None
                ),
                "data_link": f"data/{quote(safe_file_stem(table))}.html" if data_count else None,
                "csv_link": (
                    f"data/{quote(safe_file_stem(table))}.csv"
                    if export_csv and data_count
                    else None
                ),
            }
        )
    return rows


def build_index_data(
    tables,
    schema_counts,
    data_counts,
    errors,
    inventory,
    check_schema,
    comparing_time,
    export_csv=False,
) -> dict:
    """Builds the data for the summary page (issue #102): run parameters,
    totals, per-table rows with links, errors and table composition."""
    # pylint: disable=too-many-arguments,too-many-positional-arguments
    rows = build_index_rows(tables, schema_counts, data_counts, errors, export_csv)
    with_diffs = sum(1 for row in rows if row["schema_diff_rows"] or row["data_diff_rows"])
    return {
        "generated": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
        "check_schema": check_schema,
        "comparing_time": str(comparing_time),
        "totals": {"tables": len(rows), "with_diffs": with_diffs, "errors": len(errors)},
        "rows": rows,
        "errors": dict(sorted(errors.items())),
        "inventory": inventory,
    }


def publish_index_link(progress_window, index_report) -> None:
    """Publishes the summary page link to the dedicated GUI label so it
    never displaces the per-table result links"""
    report_uri = quote(str(index_report).replace("\\", "/"))
    link = f'<a href="file:///{report_uri}">{index_report}</a>'
    progress_window.set_index_label(f" Comparison summary wrote to {link}", True)


def write_result_reports(
    variables, schema_counts, data_counts, errors, check_schema, comparing_time, progress_window
) -> dict:
    """Writes inventory.html and index.html and publishes their links to the
    dedicated GUI labels (issues #101, #102). Returns the inventory dict for
    the comparing summary."""
    # pylint: disable=too-many-arguments,too-many-positional-arguments
    logger: logging.Logger = variables.sql_variables.logger
    result_dir = variables.system_config.directories.result_dir
    inventory = build_inventory(variables.sql_variables.tables)
    inventory_report = write_inventory_report(inventory, result_dir, logger)
    if progress_window is not None and any(inventory.values()):
        publish_inventory_link(progress_window, inventory_report)
    index = build_index_data(
        variables.sql_variables.tables.get_compare(),
        schema_counts,
        data_counts,
        errors,
        inventory,
        check_schema,
        comparing_time,
        variables.default_values.checks_customization.get("export_csv"),
    )
    index_report = write_index_report(index, result_dir, logger)
    if progress_window is not None:
        publish_index_link(progress_window, index_report)
    return inventory


def start(variables, progress_window=None) -> dict:
    """Starts headless comparing. Returns summary of comparison:
    {'tables': {table: {'schema_diff_rows': int | None, 'data_diff_rows': int | None}},
     'errors': {table: 'error message'},
     'inventory': {'missing_in_prod': [...], 'missing_in_test': [...],
                   'skipped_with_reason': {table: 'reason'},
                   'structure_drift': {table: 'reason'}}} — errors non-empty
    means some tables could not be compared (never confuse a failed run with
    no diff); inventory exposes composition mismatches (issue #101).
    With fail_fast enabled (issue #103) the run stops after the first
    failing table: not-yet-processed tables get None counts and no error."""
    logger: logging.Logger = variables.sql_variables.logger
    tables = variables.sql_variables.tables.get_compare()
    check_schema = variables.default_values.checks_customization.get("check_schema")
    fail_fast = variables.default_values.checks_customization.get("fail_fast")
    errors: dict = {}
    try:
        variables.default_values.report_template_rendered = load_report_template(
            getattr(variables.default_values, "report_template", None), logger
        )
    except ValueError as err:
        logger.error("Comparing aborted: %s", err)
        errors["report_template"] = str(err)
        return {
            "tables": {
                table: {"schema_diff_rows": None, "data_diff_rows": None} for table in tables
            },
            "errors": errors,
            "inventory": {
                "missing_in_prod": [],
                "missing_in_test": [],
                "skipped_with_reason": {},
                "structure_drift": {},
            },
        }
    if check_schema:
        metadata_comparing_time, schema_counts, schema_errors = check_tables_metadata(
            variables, tables, progress_window, fail_fast
        )
        errors.update(schema_errors)
    else:
        logger.info("Schema checking disabled...")
        metadata_comparing_time, schema_counts, schema_errors = timedelta(0), {}, {}
    if fail_fast and errors:
        logger.warning(
            "fail_fast is enabled, comparing stopped after first error; data comparing skipped"
        )
        data_comparing_time, data_counts, data_errors = timedelta(0), {}, {}
    else:
        data_comparing_time, data_counts, data_errors = check_tables_data(
            variables, tables, progress_window, fail_fast
        )
    errors.update(data_errors)
    logger.info(f"Comparing task finished takes {metadata_comparing_time + data_comparing_time}")
    inventory = write_result_reports(
        variables,
        schema_counts,
        data_counts,
        errors,
        check_schema,
        metadata_comparing_time + data_comparing_time,
        progress_window,
    )
    return {
        "tables": {
            table: {
                "schema_diff_rows": schema_counts.get(table),
                "data_diff_rows": data_counts.get(table),
            }
            for table in tables
        },
        "errors": errors,
        "inventory": inventory,
    }


def check_tables_metadata(variables, tables, progress_window, fail_fast=False):
    """Method compares table's metadata.
    Returns (elapsed timedelta, {table: diff rows count}, {table: error message}).
    With fail_fast the loop stops after the first failed table."""
    logger: logging.Logger = variables.sql_variables.logger
    if not tables:
        logger.warning("Tables list is empty, there is nothing to compare...")
        return timedelta(0), {}, {}
    schema_start_time = datetime.now(timezone.utc)
    if progress_window is not None:
        progress_window.set_comparing_title("Comparing metadata...")
    schema_counts: dict = {}
    errors: dict = {}
    for table in tables:
        schema_counts[table] = check_table_metadata(
            table, tables, variables, progress_window, errors
        )
        if fail_fast and errors:
            logger.warning("fail_fast is enabled, schema comparing stopped after %s", table)
            break
    schema_comparing_time = datetime.now(timezone.utc) - schema_start_time
    logger.info(f"Comparing of schemas finished in {schema_comparing_time}")
    if progress_window is not None:
        if errors:
            progress_window.set_schema_label(
                f"Schema comparing finished with errors in {schema_comparing_time}..."
            )
        else:
            progress_window.set_schema_label(f"Schemas compared in {schema_comparing_time}...")
    return schema_comparing_time, schema_counts, errors


def check_table_metadata(table, tables, variables, progress_window, errors) -> int:
    """Method compares metadata of one proper table, returns diff rows count"""
    schema_columns = variables.default_values.selected_schema_columns

    def compare(current_table):
        return variables.sql_variables.compare_table_metadata(current_table, schema_columns)

    count, error = process_table(
        table,
        tables,
        variables,
        progress_window,
        compare,
        variables.system_config.directories.metadata_dir,
        progress_window.set_schema_progress if progress_window else None,
        progress_window.set_schema_label if progress_window else None,
    )
    if error is not None:
        errors[table] = error
    return count


def check_tables_data(variables, tables, progress_window, fail_fast=False):
    """Method compares table's data.
    Returns (elapsed timedelta, {table: diff rows count}, {table: error message}).
    With fail_fast the loop stops after the first failed table; a set
    cancel_event stops the loop before the next table (issue #107)."""
    logger: logging.Logger = variables.sql_variables.logger
    if not tables:
        logger.warning("Tables list is empty, there is nothing to compare...")
        return timedelta(0), {}, {}
    data_start_time = datetime.now(timezone.utc)
    if progress_window is not None:
        progress_window.set_comparing_title("Comparing data...")
    cancel_event = getattr(variables, "cancel_event", None)
    data_counts: dict = {}
    errors: dict = {}
    for table in tables:
        if cancel_event is not None and cancel_event.is_set():
            logger.warning("Comparison cancelled by user, remaining tables are skipped")
            break
        data_counts[table] = check_table_data(table, tables, variables, progress_window, errors)
        if fail_fast and errors:
            logger.warning("fail_fast is enabled, data comparing stopped after %s", table)
            break
    data_comparing_time = datetime.now(timezone.utc) - data_start_time
    logger.info(f"Comparing of data finished in {data_comparing_time}")
    if progress_window is not None:
        if errors:
            progress_window.set_data_label(
                f"Data comparing finished with errors in {data_comparing_time}..."
            )
        else:
            progress_window.set_data_label(f"Data compared in {data_comparing_time}...")
    return data_comparing_time, data_counts, errors


def make_csv_exporter(variables):
    """Returns a csv_writer callback when the export option is enabled,
    else None (issue #104). The writer puts CSV files next to the HTML
    reports in the data directory."""
    if not variables.default_values.checks_customization.get("export_csv"):
        return None
    data_dir = variables.system_config.directories.data_dir
    logger = variables.sql_variables.logger

    def export_csv_writer(result, current_table):
        """Writes the CSV export of the diff rows"""
        write_table_csv(result, current_table, data_dir, logger)

    return export_csv_writer


def _as_int(value):
    """Coerces a config constant to int; missing or unparseable values give None.

    Float-like strings are accepted when they are whole ('1.0' -> 1) and
    rejected otherwise ('1.5' -> None), so a fractional batch size never
    silently disables the setting."""
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        pass
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return int(parsed) if parsed.is_integer() else None


def check_table_data(table, tables, variables, progress_window, errors) -> int:
    """Method compares data in one proper table, returns diff rows count"""
    excluded_columns = variables.sql_variables.columns.excluded
    default_values = variables.default_values

    def compare(current_table):
        return variables.sql_variables.compare_data(
            current_table,
            excluded_columns,
            keys=default_values.keys,
            batch_size=_as_int(default_values.constants.get("comparing_step")),
            timeout_seconds=(_as_int(default_values.constants.get("table_timeout")) or 0) * 60,
            cancel_event=getattr(variables, "cancel_event", None),
        )

    count, error = process_table(
        table,
        tables,
        variables,
        progress_window,
        compare,
        variables.system_config.directories.data_dir,
        progress_window.set_data_progress if progress_window else None,
        progress_window.set_data_label if progress_window else None,
        make_csv_exporter(variables),
    )
    if error is not None:
        errors[table] = error
    return count


def publish_result_link(progress_window, report_path) -> None:
    """Publishes the written report link to the per-table result label"""
    report_uri = quote(str(report_path).replace("\\", "/"))
    link = f'<a href="file:///{report_uri}">{report_path}</a>'
    progress_window.set_result_label(f" Result of comparing wrote to {link}", True)


def process_table(
    table,
    tables,
    variables,
    progress_window,
    compare,
    directory,
    progress_setter,
    label_setter,
    csv_writer=None,
) -> tuple[int, str | None]:
    """Common per-table pipeline: compare table, write diff, update progress.
    Returns (count of differing rows, error message or None); comparison
    failures are captured instead of aborting the whole run. csv_writer is
    called with the comparison result only from the data phase (issue #104)."""
    # pylint: disable=too-many-arguments,too-many-positional-arguments
    logger: logging.Logger = variables.sql_variables.logger
    failure: str | None = None
    try:
        result = compare(table)
    except Exception as err:  # pylint: disable=broad-exception-caught
        logger.exception("Comparing of table %s failed", table)
        failure = f"{type(err).__name__}: {err}"
        result = ([], [])
    report_path = write_to_file(
        result,
        table,
        directory,
        logger,
        getattr(variables.default_values, "report_template_rendered", None),
    )
    if csv_writer is not None:
        csv_writer(result, table)
    completed = _report_table_progress(
        progress_window, tables, table, failure, report_path, progress_setter, label_setter
    )
    logger.info(f"Checked table {table}, {completed}% of total tables")
    return len(result[1]), failure


def _report_table_progress(
    progress_window,
    tables,
    table,
    failure,
    report_path,
    progress_setter,
    label_setter,
) -> int:
    """Updates the progress window for one table; returns the percent done."""
    # pylint: disable=too-many-arguments,too-many-positional-arguments
    completed = completed_percent(tables, table)
    if progress_window is not None:
        progress_setter(completed)
        label_setter(
            f"Processing of {table} table failed..."
            if failure
            else f"Processing of {table} table..."
        )
        if report_path is not None:
            publish_result_link(progress_window, report_path)
    return completed


def completed_percent(tables, table) -> int:
    """Returns percent of processed tables, capped to 100"""
    position = tables.index(table) + 1
    completed = min(100, round(position * 100 / len(tables)))
    if position == len(tables):
        completed = 100
    return completed
