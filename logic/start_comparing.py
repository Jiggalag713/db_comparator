"""Stores logic for comparing"""

import json
import logging
import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed

from datetime import datetime, timedelta, timezone
from urllib.parse import quote

from helpers.helper import (
    load_report_template,
    max_parallel_workers,
    safe_file_stem,
    write_index_report,
    write_inventory_report,
    write_schema_report,
    write_table_csv,
    write_to_file,
    write_views_report,
)
from helpers import incremental_helper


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


def build_index_rows(  # pylint: disable=too-many-arguments,too-many-positional-arguments
    tables, schema_counts, data_counts, errors, export_csv=False, limit=0
) -> list:
    """Builds per-table index entries with statuses and relative report links.

    A report link is emitted only when the corresponding diff was written
    (write_to_file stores the report exactly when rows differ). The CSV link
    is added when the export is enabled and data rows differ (issue #104).
    limit is the effective csv_max_rows value (0 = unlimited): when the full
    diff exceeds it, the row carries csv_truncated (issue #132)."""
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
                "csv_truncated": bool(export_csv and limit and data_count and data_count > limit),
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
    limit=0,
    views_diff_rows=None,
    views_link=None,
) -> dict:
    """Builds the data for the summary page (issue #102): run parameters,
    totals, per-table rows with links, errors and table composition.
    views_diff_rows/views_link carry the database-level views comparison
    (issue #129); None disables the views section. limit marks truncated
    CSV exports (issue #132)."""
    # pylint: disable=too-many-arguments,too-many-positional-arguments
    rows = build_index_rows(tables, schema_counts, data_counts, errors, export_csv, limit)
    with_diffs = sum(1 for row in rows if row["schema_diff_rows"] or row["data_diff_rows"])
    return {
        "generated": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
        "check_schema": check_schema,
        "comparing_time": str(comparing_time),
        "totals": {"tables": len(rows), "with_diffs": with_diffs, "errors": len(errors)},
        "views_diff_rows": views_diff_rows,
        "views_link": file_link(views_link) if views_link else None,
        "rows": rows,
        "errors": dict(sorted(errors.items())),
        "inventory": inventory,
    }


def file_link(path) -> str:
    """Formats a report path as a file:/// URI for HTML links"""
    report_uri = quote(str(path).replace("\\", "/"))
    return f"file:///{report_uri}"


def publish_index_link(progress_window, index_report) -> None:
    """Publishes the summary page link to the dedicated GUI label so it
    never displaces the per-table result links"""
    link = f'<a href="{file_link(index_report)}">{index_report}</a>'
    progress_window.set_index_label(f" Comparison summary wrote to {link}", True)


def write_result_reports(
    variables,
    schema_counts,
    data_counts,
    errors,
    check_schema,
    comparing_time,
    progress_window,
    views_diff_rows=None,
    views_link=None,
    limit=0,
) -> dict:
    """Writes inventory.html and index.html and publishes their links to the
    dedicated GUI labels (issues #101, #102). Returns the inventory dict for
    the comparing summary. views_diff_rows/views_link add the views section
    to the summary page (issue #129). limit is the csv_max_rows value
    computed once per run (issue #132)."""
    # pylint: disable=too-many-arguments,too-many-positional-arguments,too-many-locals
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
        limit,
        views_diff_rows,
        views_link,
    )
    index_report = write_index_report(index, result_dir, logger)
    if progress_window is not None:
        publish_index_link(progress_window, index_report)
    return inventory


def check_views(variables, errors) -> tuple[int | None, str | None]:
    """Compares views once per run (issue #129): views belong to the
    database, not to a table. Returns (differing views count, views.html
    report path); a comparison failure is captured under the 'views' key
    instead of aborting the run."""
    logger: logging.Logger = variables.sql_variables.logger
    try:
        _names, rows = variables.sql_variables.compare_views()
    except Exception as err:  # pylint: disable=broad-exception-caught
        logger.exception("Comparing of views failed")
        errors["views"] = f"{type(err).__name__}: {err}"
        return None, None
    link = write_views_report(rows, variables.system_config.directories.result_dir, logger)
    return len(rows), link


def start(variables, progress_window=None) -> dict:  # pylint: disable=too-many-locals
    """Starts headless comparing. Returns summary of comparison:
    {'tables': {table: {'schema_diff_rows': int | None, 'data_diff_rows': int | None}},
     'views_diff_rows': int | None,
     'errors': {table: 'error message'},
     'inventory': {'missing_in_prod': [...], 'missing_in_test': [...],
                   'skipped_with_reason': {table: 'reason'},
                   'structure_drift': {table: 'reason'}}} — errors non-empty
    means some tables could not be compared (never confuse a failed run with
    no diff); inventory exposes composition mismatches (issue #101);
    views_diff_rows is the database-level views comparison count, None when
    schema checking or the views check is disabled (issue #129).
    With fail_fast enabled (issue #103) the run stops after the first
    failing table: not-yet-processed tables get None counts and no error.
    With csv_max_rows set and export_csv enabled (issue #132), a table entry
    additionally carries 'csv_truncated': True when its CSV export was
    capped (the key is absent otherwise); data_diff_rows keeps the true
    diff size."""
    logger: logging.Logger = variables.sql_variables.logger
    tables = variables.sql_variables.tables.get_compare()
    check_schema = variables.default_values.checks_customization.get("check_schema")
    fail_fast = variables.default_values.checks_customization.get("fail_fast")
    limit = csv_limit(variables)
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
        views_diff_rows, views_link = (None, None)
        if variables.default_values.checks_customization.get("check_views"):
            views_diff_rows, views_link = check_views(variables, errors)
    else:
        logger.info("Schema checking disabled...")
        metadata_comparing_time, schema_counts, schema_errors = timedelta(0), {}, {}
        views_diff_rows, views_link = None, None
    if fail_fast and errors:
        logger.warning(
            "fail_fast is enabled, comparing stopped after first error; data comparing skipped"
        )
        data_comparing_time, data_counts, data_errors = timedelta(0), {}, {}
    else:
        data_comparing_time, data_counts, data_errors = check_tables_data(
            variables, tables, progress_window, fail_fast, limit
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
        views_diff_rows,
        views_link,
        limit,
    )
    return {
        "tables": build_tables_summary(
            tables,
            schema_counts,
            data_counts,
            variables.default_values.checks_customization.get("export_csv"),
            limit,
        ),
        "views_diff_rows": views_diff_rows,
        "errors": errors,
        "inventory": inventory,
    }


def build_tables_summary(tables, schema_counts, data_counts, export_csv=False, limit=0) -> dict:
    """Builds the per-table summary entries (issue #101). The csv_truncated
    flag is added only when the CSV export of the table was capped by the
    csv_max_rows constant (issue #132), so summaries of runs without the
    CSV limit keep their previous shape."""
    summary: dict = {}
    for table in tables:
        entry = {
            "schema_diff_rows": schema_counts.get(table),
            "data_diff_rows": data_counts.get(table),
        }
        if export_csv and limit and (data_counts.get(table) or 0) > limit:
            entry["csv_truncated"] = True
        summary[table] = entry
    return summary


class _ParallelProgress:  # pylint: disable=too-few-public-methods
    """Thread-safe completed-tables counter for the parallel phase (issue #130).

    Tables finish out of order, so the percent derives from an atomic
    done-counter instead of the table index."""

    def __init__(self, total: int):
        self._lock = threading.Lock()
        self._done = 0
        self._total = total

    def next_percent(self) -> int:
        """Registers one finished table and returns the new percent done"""
        with self._lock:
            self._done += 1
            done = self._done
        if done >= self._total:
            return 100
        return min(100, round(done * 100 / self._total))


def resolve_workers(variables) -> int:
    """Returns the workers config value clamped to [1, max_parallel_workers].

    Missing or invalid values fall back to 1 (the sequential behavior);
    values above the machine limit are clamped down, so the pool never
    opens more concurrent connections than the machine can carry."""
    raw = variables.default_values.constants.get("workers")
    workers = _as_int(raw)
    if workers is None or workers < 1:
        if raw is not None:
            variables.sql_variables.logger.warning("Ignoring invalid workers value: %r", raw)
        return 1
    return min(workers, max_parallel_workers())


def _run_table_checks(  # pylint: disable=too-many-arguments,too-many-positional-arguments,too-many-locals
    variables, tables, fail_fast, cancel_event, check_one, phase
):
    """Runs check_one(table, errors, percent_getter) for every table.

    With workers <= 1 this is the sequential loop with the exact
    pre-#130 semantics (cancel check before each table, fail_fast break).
    Otherwise a ThreadPoolExecutor of resolve_workers(variables) threads
    compares the tables; a set cancel_event or a fail_fast error stops
    the not yet started tables (already running ones finish safely).
    Skipped tables have no entry in counts, so the summary reports them
    as not compared. The errors dict is mutated from the workers — its
    keys are distinct per table, which the GIL makes safe."""
    logger: logging.Logger = variables.sql_variables.logger
    workers = resolve_workers(variables)
    counts: dict = {}
    errors: dict = {}
    if workers <= 1:
        for table in tables:
            if cancel_event is not None and cancel_event.is_set():
                logger.warning("Comparison cancelled by user, remaining tables are skipped")
                break
            counts[table] = check_one(table, errors)
            if fail_fast and errors:
                logger.warning("fail_fast is enabled, %s comparing stopped after %s", phase, table)
                break
        return counts, errors
    stop = threading.Event()
    progress = _ParallelProgress(len(tables))

    def run_one(table):
        if stop.is_set() or (cancel_event is not None and cancel_event.is_set()):
            return None
        count = check_one(table, errors, progress.next_percent)
        if fail_fast and errors:
            stop.set()
        return count

    with ThreadPoolExecutor(max_workers=workers) as executor:
        futures = {executor.submit(run_one, table): table for table in tables}
        for future in as_completed(futures):
            count = future.result()
            if count is not None:
                counts[futures[future]] = count
    return counts, errors


def check_tables_metadata(variables, tables, progress_window, fail_fast=False):
    """Method compares table's metadata.
    Returns (elapsed timedelta, {table: diff rows count}, {table: error message}).
    With fail_fast the comparison stops after the first failed table;
    the workers config decides between the sequential loop and the
    parallel pool (issue #130)."""
    logger: logging.Logger = variables.sql_variables.logger
    if not tables:
        logger.warning("Tables list is empty, there is nothing to compare...")
        return timedelta(0), {}, {}
    schema_start_time = datetime.now(timezone.utc)
    if progress_window is not None:
        progress_window.set_comparing_title("Comparing metadata...")

    def check_one(table, check_errors, percent_getter=None):
        return check_table_metadata(
            table, tables, variables, progress_window, check_errors, percent_getter
        )

    schema_counts, errors = _run_table_checks(
        variables, tables, fail_fast, None, check_one, "schema"
    )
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


def schema_object_kinds(variables) -> list:
    """Returns the enabled schema object kinds (issue #129) from the
    checks customization: indexes, constraints, triggers (views are
    compared separately at database level)."""
    checks = variables.default_values.checks_customization
    return [
        kind
        for kind, check_key in (
            ("indexes", "check_indexes"),
            ("constraints", "check_constraints"),
            ("triggers", "check_triggers"),
        )
        if checks.get(check_key)
    ]


def check_table_metadata(  # pylint: disable=too-many-arguments,too-many-positional-arguments
    table, tables, variables, progress_window, errors, percent_getter=None
) -> int:
    """Method compares metadata of one proper table, returns diff rows count.

    With schema-object kinds enabled (issue #129) the comparison switches
    to compare_table_schema and the report gains a titled section per kind
    with differences; the count then covers all compared kinds.
    percent_getter overrides the index-based progress percent when tables
    are compared in parallel (issue #130)."""
    schema_columns = variables.default_values.selected_schema_columns
    kinds = schema_object_kinds(variables)
    # mypy: both branches assign; annotation keeps the two shapes compatible
    report_writer: Callable | None = None

    if kinds:

        def compare(current_table):
            return variables.sql_variables.compare_table_schema(
                current_table, schema_columns, kinds
            )

        def schema_writer(result, current_table, directory):
            return write_schema_report(
                result,
                current_table,
                directory,
                variables.sql_variables.logger,
                getattr(variables.default_values, "report_template_rendered", None),
            )

        report_writer = schema_writer

    else:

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
        report_writer=report_writer,
        percent_getter=percent_getter,
    )
    if error is not None:
        errors[table] = error
    return count


def check_tables_data(variables, tables, progress_window, fail_fast=False, limit=0):
    """Method compares table's data.
    Returns (elapsed timedelta, {table: diff rows count}, {table: error message}).
    With fail_fast the loop stops after the first failed table; a set
    cancel_event stops the loop before the next table (issue #107).
    limit is the csv_max_rows value computed once per run (issue #132)."""
    logger: logging.Logger = variables.sql_variables.logger
    if not tables:
        logger.warning("Tables list is empty, there is nothing to compare...")
        return timedelta(0), {}, {}
    data_start_time = datetime.now(timezone.utc)
    if progress_window is not None:
        progress_window.set_comparing_title("Comparing data...")
    cancel_event = getattr(variables, "cancel_event", None)

    def check_one(table, check_errors, percent_getter=None):
        return check_table_data(
            table, tables, variables, progress_window, check_errors, percent_getter, limit
        )

    data_counts, errors = _run_table_checks(
        variables, tables, fail_fast, cancel_event, check_one, "data"
    )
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


def make_csv_exporter(variables, limit=0):
    """Returns a csv_writer callback when the export option is enabled,
    else None (issue #104). The writer puts CSV files next to the HTML
    reports in the data directory; the limit caps the exported rows
    (issue #132) and is computed once per run in start()."""
    if not variables.default_values.checks_customization.get("export_csv"):
        return None
    data_dir = variables.system_config.directories.data_dir
    logger = variables.sql_variables.logger

    def export_csv_writer(result, current_table):
        """Writes the CSV export of the diff rows; the truncated flag
        returned by write_table_csv is deliberately unused here — the
        index and summary flags are derived from diff counts"""
        write_table_csv(result, current_table, data_dir, logger, limit)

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


def csv_limit(variables) -> int:
    """Effective CSV row limit from the csv_max_rows constant (issue #132);
    0 (missing, invalid or non-positive) means unlimited."""
    limit = _as_int(variables.default_values.constants.get("csv_max_rows"))
    return limit if limit and limit > 0 else 0


def check_table_data(  # pylint: disable=too-many-arguments,too-many-positional-arguments
    table, tables, variables, progress_window, errors, percent_getter=None, limit=0
) -> int:
    """Method compares data in one proper table, returns diff rows count.
    percent_getter overrides the index-based progress percent when tables
    are compared in parallel (issue #130). limit is the csv_max_rows value
    computed once per run (issue #132)."""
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
            watermarks=default_values.watermarks,
            checksums=default_values.checksums,
            marks_path=incremental_helper.marks_path(
                variables.system_config.directories.service_dir
            ),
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
        make_csv_exporter(variables, limit),
        percent_getter=percent_getter,
    )
    if error is not None:
        errors[table] = error
    return count


def publish_result_link(progress_window, report_path) -> None:
    """Publishes the written report link to the per-table result label"""
    link = f'<a href="{file_link(report_path)}">{report_path}</a>'
    progress_window.set_result_label(f" Result of comparing wrote to {link}", True)


def total_diff_rows(result) -> int:
    """Unified differing-row count for both comparison result shapes:
    plain (columns, rows) tuples from the data/columns kinds and
    SchemaDiffResult objects from the schema-object kinds (issue #129)."""
    if isinstance(result, tuple):
        return len(result[1])
    return result.total_rows()


def process_table(  # pylint: disable=too-many-locals
    table,
    tables,
    variables,
    progress_window,
    compare,
    directory,
    progress_setter,
    label_setter,
    csv_writer=None,
    report_writer=None,
    percent_getter=None,
) -> tuple[int, str | None]:
    """Common per-table pipeline: compare table, write diff, update progress.
    Returns (count of differing rows, error message or None); comparison
    failures are captured instead of aborting the whole run. csv_writer is
    called with the comparison result only from the data phase (issue #104).
    report_writer replaces the default single-table HTML writer when the
    result carries extra sections (schema objects, issue #129).
    percent_getter overrides the index-based progress percent when tables
    are compared in parallel (issue #130)."""
    # pylint: disable=too-many-arguments,too-many-positional-arguments
    logger: logging.Logger = variables.sql_variables.logger
    failure: str | None = None
    try:
        result = compare(table)
    except Exception as err:  # pylint: disable=broad-exception-caught
        logger.exception("Comparing of table %s failed", table)
        failure = f"{type(err).__name__}: {err}"
        result = ([], [])
    if report_writer is not None:
        report_path = report_writer(result, table, directory)
    else:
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
        progress_window,
        tables,
        table,
        failure,
        report_path,
        progress_setter,
        label_setter,
        percent_getter,
    )
    logger.info(f"Checked table {table}, {completed}% of total tables")
    return total_diff_rows(result), failure


def _report_table_progress(
    progress_window,
    tables,
    table,
    failure,
    report_path,
    progress_setter,
    label_setter,
    percent_getter=None,
) -> int:
    """Updates the progress window for one table; returns the percent done.

    percent_getter overrides the index-based percent in the parallel phase
    where tables finish out of order (issue #130)."""
    # pylint: disable=too-many-arguments,too-many-positional-arguments
    if percent_getter is not None:
        completed = percent_getter()
    else:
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
