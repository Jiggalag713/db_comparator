"""Stores logic for comparing"""

import json
import logging
import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass

from datetime import datetime, timedelta, timezone
from urllib.parse import quote

from configuration.sql_variables import CompareOptions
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
from helpers.guards import LoggedSuppress


@dataclass
class CsvOptions:
    """CSV export settings of one run (issues #104, #132): the export
    switch and the effective csv_max_rows row limit (0 = unlimited)."""

    enabled: bool = False
    limit: int = 0


@dataclass
class RunTotals:
    """Aggregated results of the schema and data phases, handed to the
    report writers and the comparing summary (issues #101, #102, #129)."""

    schema_counts: dict
    data_counts: dict
    errors: dict
    check_schema: bool
    comparing_time: timedelta
    views: tuple = (None, None)  # (differing views count, views.html path)


@dataclass
class TableReports:
    """Where and how one table's diff is persisted (issues #104, #129)."""

    directory: str
    csv_writer: Callable | None = None
    report_writer: Callable | None = None


@dataclass
class TableProgress:
    """Progress reporting of one phase: the target window, its per-table
    setters and the parallel-phase percent override (issue #130)."""

    window: object | None
    setter: Callable | None
    label: Callable | None
    percent: Callable | None = None

    def percent_done(self, tables, table) -> int:
        """Returns the progress percent for the just-finished table"""
        if self.percent is not None:
            return self.percent()
        return completed_percent(tables, table)

    def report(self, tables, table, failure, report_path) -> int:
        """Updates the progress window for one table; returns percent done.

        The label mentions the failure so the user sees the table that
        could not be compared; the report link is published to the
        dedicated result label so it never displaces the progress."""
        completed = self.percent_done(tables, table)
        if self.window is not None and self.setter is not None and self.label is not None:
            self.setter(completed)
            self.label(
                f"Processing of {table} table failed..."
                if failure
                else f"Processing of {table} table..."
            )
            if report_path is not None:
                publish_result_link(self.window, report_path)
        return completed


@dataclass
class PhaseContext:
    """Shared context of one comparing phase (metadata or data)."""

    tables: list
    variables: object
    progress_window: object | None


@dataclass
class TableSweep:
    """How one phase sweeps its tables: per-table callback and the
    cancel/fail_fast stop policy (issues #103, #107, #130)."""

    check_one: Callable
    fail_fast: bool = False
    cancel_event: threading.Event | None = None
    phase: str = "tables"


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
        "missing_in_prod": sorted(tables_store.missing.get("prod", [])),
        "missing_in_test": sorted(tables_store.missing.get("test", [])),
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


def build_index_rows(tables, schema_counts, data_counts, errors, csv=None) -> list:
    """Builds per-table index entries with statuses and relative report links.

    A report link is emitted only when the corresponding diff was written
    (write_to_file stores the report exactly when rows differ). The CSV link
    is added when the export is enabled and data rows differ (issue #104).
    csv.limit is the effective csv_max_rows value (0 = unlimited): when the
    full diff exceeds it, the row carries csv_truncated (issue #132)."""
    csv = csv if csv is not None else CsvOptions()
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
                    if csv.enabled and data_count
                    else None
                ),
                "csv_truncated": bool(
                    csv.enabled and csv.limit and data_count and data_count > csv.limit
                ),
            }
        )
    return rows


def build_index_data(tables, inventory, totals, csv=None) -> dict:
    """Builds the data for the summary page (issue #102): run parameters,
    totals, per-table rows with links, errors and table composition.
    totals.views carries the database-level views comparison as a
    (differing count, report path) pair (issue #129); a (None, None) pair
    disables the views section. csv.limit marks truncated CSV exports
    (issue #132)."""
    csv = csv if csv is not None else CsvOptions()
    views_diff_rows, views_link = totals.views
    rows = build_index_rows(tables, totals.schema_counts, totals.data_counts, totals.errors, csv)
    with_diffs = sum(1 for row in rows if row["schema_diff_rows"] or row["data_diff_rows"])
    return {
        "generated": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
        "check_schema": totals.check_schema,
        "comparing_time": str(totals.comparing_time),
        "totals": {
            "tables": len(rows),
            "with_diffs": with_diffs,
            "errors": len(totals.errors),
        },
        "views_diff_rows": views_diff_rows,
        "views_link": file_link(views_link) if views_link else None,
        "rows": rows,
        "errors": dict(sorted(totals.errors.items())),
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


def write_result_reports(variables, totals, csv, progress_window=None) -> dict:
    """Writes inventory.html and index.html and publishes their links to the
    dedicated GUI labels (issues #101, #102). Returns the inventory dict for
    the comparing summary. totals carries the phase results (counts, errors,
    comparing time, views pair) and csv the export settings (issue #132)."""
    logger: logging.Logger = variables.sql_variables.logger
    result_dir = variables.system_config.directories.result_dir
    inventory = build_inventory(variables.sql_variables.tables)
    inventory_report = write_inventory_report(inventory, result_dir, logger)
    if progress_window is not None and any(inventory.values()):
        publish_inventory_link(progress_window, inventory_report)
    index = build_index_data(
        variables.sql_variables.tables.get_compare(),
        inventory,
        totals,
        csv,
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
    guard = LoggedSuppress(logger, "Comparing of views failed", Exception)
    with guard:
        _names, rows = variables.sql_variables.compare_views()
    if guard.failed():
        errors["views"] = guard.error_text()
        return None, None
    link = write_views_report(rows, variables.system_config.directories.result_dir, logger)
    return len(rows), link


def _empty_summary(tables, errors) -> dict:
    """Summary shape for an aborted run: every table stays without counts
    (never confuse a failed run with no diff), inventory is empty."""
    return {
        "tables": {table: {"schema_diff_rows": None, "data_diff_rows": None} for table in tables},
        "errors": errors,
        "inventory": {
            "missing_in_prod": [],
            "missing_in_test": [],
            "skipped_with_reason": {},
            "structure_drift": {},
        },
    }


def _schema_phase(variables, tables, progress_window, totals) -> tuple:
    """Runs the metadata phase and the views check. Returns
    (elapsed timedelta, schema counts, views pair); the views pair is
    (None, None) when schema checking or the views check is disabled
    (issue #129). Phase errors are collected into totals.errors."""
    logger: logging.Logger = variables.sql_variables.logger
    checks = variables.default_values.checks_customization
    if not checks.get("check_schema"):
        logger.info("Schema checking disabled...")
        return timedelta(0), {}, (None, None)
    fail_fast = checks.get("fail_fast")
    elapsed, counts, phase_errors = check_tables_metadata(
        variables, tables, progress_window, fail_fast
    )
    totals.errors.update(phase_errors)
    views: tuple[int | None, str | None] = (None, None)
    if checks.get("check_views"):
        views = check_views(variables, totals.errors)
    return elapsed, counts, views


def _data_phase(variables, tables, progress_window, totals, limit) -> tuple:
    """Runs the data phase unless fail_fast already collected an error
    (issue #103): then the phase is skipped with zero counts. Returns
    (elapsed timedelta, data counts); errors go into totals.errors."""
    logger: logging.Logger = variables.sql_variables.logger
    fail_fast = variables.default_values.checks_customization.get("fail_fast")
    if fail_fast and totals.errors:
        logger.warning(
            "fail_fast is enabled, comparing stopped after first error; data comparing skipped"
        )
        return timedelta(0), {}
    elapsed, counts, phase_errors = check_tables_data(
        variables, tables, progress_window, fail_fast, limit
    )
    totals.errors.update(phase_errors)
    return elapsed, counts


def _finish(variables, tables, totals, csv, progress_window) -> dict:
    """Writes the reports and assembles the comparing summary"""
    inventory = write_result_reports(variables, totals, csv, progress_window)
    return {
        "tables": build_tables_summary(tables, totals.schema_counts, totals.data_counts, csv),
        "views_diff_rows": totals.views[0],
        "errors": totals.errors,
        "inventory": inventory,
    }


def _compare_all(variables, progress_window, errors) -> dict:
    """Orchestrates the schema and data phases and the report writing.
    errors is the shared error dict started by start() (it already
    carries the report-template error when template loading failed)."""
    logger: logging.Logger = variables.sql_variables.logger
    tables = variables.sql_variables.tables.get_compare()
    check_schema = variables.default_values.checks_customization.get("check_schema")
    limit = csv_limit(variables)
    totals = RunTotals(
        schema_counts={},
        data_counts={},
        errors=errors,
        check_schema=check_schema,
        comparing_time=timedelta(0),
    )
    csv = CsvOptions(
        enabled=bool(variables.default_values.checks_customization.get("export_csv")),
        limit=limit,
    )
    meta_time, schema_counts, views = _schema_phase(variables, tables, progress_window, totals)
    totals.schema_counts = schema_counts
    totals.views = views
    data_time, data_counts = _data_phase(variables, tables, progress_window, totals, limit)
    totals.data_counts = data_counts
    totals.comparing_time = meta_time + data_time
    logger.info(f"Comparing task finished takes {totals.comparing_time}")
    return _finish(variables, tables, totals, csv, progress_window)


def start(variables, progress_window=None) -> dict:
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
    errors: dict = {}
    try:
        variables.default_values.report.rendered = load_report_template(
            variables.default_values.report.template, logger
        )
    except ValueError as err:
        logger.error("Comparing aborted: %s", err)
        errors["report_template"] = str(err)
        return _empty_summary(variables.sql_variables.tables.get_compare(), errors)
    return _compare_all(variables, progress_window, errors)


def build_tables_summary(tables, schema_counts, data_counts, csv=None) -> dict:
    """Builds the per-table summary entries (issue #101). The csv_truncated
    flag is added only when the CSV export of the table was capped by the
    csv_max_rows constant (issue #132), so summaries of runs without the
    CSV limit keep their previous shape."""
    csv = csv if csv is not None else CsvOptions()
    summary: dict = {}
    for table in tables:
        entry = {
            "schema_diff_rows": schema_counts.get(table),
            "data_diff_rows": data_counts.get(table),
        }
        if csv.enabled and csv.limit and (data_counts.get(table) or 0) > csv.limit:
            entry["csv_truncated"] = True
        summary[table] = entry
    return summary


def make_parallel_progress(total: int):
    """Returns a thread-safe completed-tables counter for the parallel phase
    (issue #130).

    Tables finish out of order, so the percent derives from an atomic
    done-counter instead of the table index. The returned callable
    registers one finished table and reports the new percent done."""

    lock = threading.Lock()
    done = 0

    def next_percent() -> int:
        """Registers one finished table and returns the new percent done"""
        nonlocal done
        with lock:
            done += 1
            finished = done
        if finished >= total:
            return 100
        return min(100, round(finished * 100 / total))

    return next_percent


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


def _run_table_checks(context, sweep) -> tuple[dict, dict]:
    """Runs sweep.check_one(table, errors, percent_getter) for every table
    of the phase context.

    With workers <= 1 this is the sequential loop with the exact
    pre-#130 semantics (cancel check before each table, fail_fast break).
    Otherwise a ThreadPoolExecutor of resolve_workers(variables) threads
    compares the tables; a set cancel_event or a fail_fast error stops
    the not yet started tables (already running ones finish safely).
    Skipped tables have no entry in counts, so the summary reports them
    as not compared. The errors dict is mutated from the workers — its
    keys are distinct per table, which the GIL makes safe."""
    logger: logging.Logger = context.variables.sql_variables.logger
    workers = resolve_workers(context.variables)
    counts: dict = {}
    errors: dict = {}
    if workers <= 1:
        for table in context.tables:
            if sweep.cancel_event is not None and sweep.cancel_event.is_set():
                logger.warning("Comparison cancelled by user, remaining tables are skipped")
                break
            counts[table] = sweep.check_one(table, errors)
            if sweep.fail_fast and errors:
                logger.warning(
                    "fail_fast is enabled, %s comparing stopped after %s", sweep.phase, table
                )
                break
        return counts, errors
    stop = threading.Event()
    next_percent = make_parallel_progress(len(context.tables))

    def run_one(table):
        if stop.is_set() or (sweep.cancel_event is not None and sweep.cancel_event.is_set()):
            return None
        count = sweep.check_one(table, errors, next_percent)
        if sweep.fail_fast and errors:
            stop.set()
        return count

    with ThreadPoolExecutor(max_workers=workers) as executor:
        futures = {executor.submit(run_one, table): table for table in context.tables}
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
            PhaseContext(tables, variables, progress_window), table, check_errors, percent_getter
        )

    schema_counts, errors = _run_table_checks(
        PhaseContext(tables, variables, progress_window),
        TableSweep(check_one, fail_fast=fail_fast, phase="schema"),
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


def check_table_metadata(context, table, errors, percent_getter=None) -> int:
    """Method compares metadata of one proper table, returns diff rows count.

    With schema-object kinds enabled (issue #129) the comparison switches
    to compare_table_schema and the report gains a titled section per kind
    with differences; the count then covers all compared kinds.
    percent_getter overrides the index-based progress percent when tables
    are compared in parallel (issue #130)."""
    variables = context.variables
    progress_window = context.progress_window
    schema_columns = variables.default_values.schema.selected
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
                variables.default_values.report.rendered,
            )

        report_writer = schema_writer

    else:

        def compare(current_table):
            return variables.sql_variables.compare_table_metadata(current_table, schema_columns)

    count, error = process_table(
        context,
        table,
        compare,
        TableReports(
            directory=variables.system_config.directories.metadata_dir,
            report_writer=report_writer,
        ),
        TableProgress(
            window=progress_window,
            setter=progress_window.set_schema_progress if progress_window else None,
            label=progress_window.set_schema_label if progress_window else None,
            percent=percent_getter,
        ),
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
            PhaseContext(tables, variables, progress_window),
            table,
            check_errors,
            percent_getter,
            limit,
        )

    data_counts, errors = _run_table_checks(
        PhaseContext(tables, variables, progress_window),
        TableSweep(check_one, fail_fast=fail_fast, cancel_event=cancel_event, phase="data"),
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


def check_table_data(context, table, errors, percent_getter=None, limit=0) -> int:
    """Method compares data in one proper table, returns diff rows count.
    percent_getter overrides the index-based progress percent when tables
    are compared in parallel (issue #130). limit is the csv_max_rows value
    computed once per run (issue #132)."""
    variables = context.variables
    progress_window = context.progress_window
    default_values = variables.default_values

    def compare(current_table):
        return variables.sql_variables.compare_data(
            current_table,
            variables.sql_variables.columns.excluded,
            CompareOptions(
                keys=default_values.stores.keys,
                batch_size=_as_int(default_values.constants.get("comparing_step")),
                timeout_seconds=(_as_int(default_values.constants.get("table_timeout")) or 0) * 60,
                cancel_event=getattr(variables, "cancel_event", None),
                watermarks=default_values.stores.watermarks,
                checksums=default_values.stores.checksums,
                marks_path=incremental_helper.marks_path(
                    variables.system_config.directories.service_dir
                ),
            ),
        )

    count, error = process_table(
        context,
        table,
        compare,
        TableReports(
            directory=variables.system_config.directories.data_dir,
            csv_writer=make_csv_exporter(variables, limit),
        ),
        TableProgress(
            window=progress_window,
            setter=progress_window.set_data_progress if progress_window else None,
            label=progress_window.set_data_label if progress_window else None,
            percent=percent_getter,
        ),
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
    if hasattr(result, "total_rows"):
        return result.total_rows()
    return len(result[1])


def process_table(context, table, compare, reports, progress) -> tuple[int, str | None]:
    """Common per-table pipeline: compare table, write diff, update progress.
    Returns (count of differing rows, error message or None); comparison
    failures are captured instead of aborting the whole run. reports carries
    the target directory and the optional csv/report writers (issue #104,
    #129); progress carries the window setters and the parallel percent
    override (issue #130)."""
    logger: logging.Logger = context.variables.sql_variables.logger
    failure: str | None = None
    guard = LoggedSuppress(logger, f"Comparing of table {table} failed", Exception)
    with guard:
        result = compare(table)
    if guard.failed():
        failure = guard.error_text()
        result = ([], [])
    if reports.report_writer is not None:
        report_path = reports.report_writer(result, table, reports.directory)
    else:
        report_path = write_to_file(
            result,
            table,
            reports.directory,
            logger,
            context.variables.default_values.report.rendered,
        )
    if reports.csv_writer is not None:
        reports.csv_writer(result, table)
    completed = progress.report(context.tables, table, failure, report_path)
    logger.info(f"Checked table {table}, {completed}% of total tables")
    return total_diff_rows(result), failure


def completed_percent(tables, table) -> int:
    """Returns percent of processed tables, capped to 100"""
    position = tables.index(table) + 1
    completed = min(100, round(position * 100 / len(tables)))
    if position == len(tables):
        completed = 100
    return completed
