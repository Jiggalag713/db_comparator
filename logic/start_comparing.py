"""Stores logic for comparing"""
import json
import logging

from datetime import datetime, timedelta, timezone

from helpers.helper import write_to_file


def write_summary(variables, summary) -> str:
    """Saves comparing summary to the result directory, returns its path.
    Used by both headless and UI modes (issue #52 unification)"""
    summary_path = f'{variables.system_config.directories.result_dir}summary.json'
    with open(summary_path, 'w', encoding='utf-8') as file:
        json.dump(summary, file, indent=2)
    variables.logger.info('Comparing summary saved to %s', summary_path)
    return summary_path


def start(variables, progress_window=None) -> dict:
    """Starts headless comparing. Returns summary of comparison:
    {'tables': {table: {'schema_diff_rows': int | None, 'data_diff_rows': int}}}"""
    logger: logging.Logger = variables.sql_variables.logger
    tables = variables.sql_variables.tables.get_compare()
    check_schema = variables.default_values.checks_customization.get('check_schema')
    if check_schema:
        metadata_comparing_time, schema_counts = check_tables_metadata(variables, tables,
                                                                       progress_window)
    else:
        logger.info("Schema checking disabled...")
        metadata_comparing_time, schema_counts = timedelta(0), {}
    data_comparing_time, data_counts = check_tables_data(variables, tables, progress_window)
    logger.info(f"Comparing task finished takes {metadata_comparing_time + data_comparing_time}")
    return {'tables': {table: {'schema_diff_rows': schema_counts.get(table),
                               'data_diff_rows': data_counts.get(table)}
                       for table in tables}}


def check_tables_metadata(variables, tables, progress_window):
    """Method compares table's metadata.
    Returns (elapsed timedelta, {table: diff rows count})"""
    logger: logging.Logger = variables.sql_variables.logger
    if not tables:
        logger.warning('Tables list is empty, there is nothing to compare...')
        return timedelta(0), {}
    schema_start_time = datetime.now(timezone.utc)
    if progress_window is not None:
        progress_window.set_comparing_title("Comparing metadata...")
    schema_counts = {}
    for table in tables:
        schema_counts[table] = check_table_metadata(table, tables, variables, progress_window)
    schema_comparing_time = datetime.now(timezone.utc) - schema_start_time
    logger.info(f'Comparing of schemas finished in {schema_comparing_time}')
    if progress_window is not None:
        progress_window.set_schema_label(f'Schemas successfully compared '
                                         f'in {schema_comparing_time}...')
    return schema_comparing_time, schema_counts


def check_table_metadata(table, tables, variables, progress_window) -> int:
    """Method compares metadata of one proper table, returns diff rows count"""
    schema_columns = variables.default_values.selected_schema_columns

    def compare(current_table):
        return variables.sql_variables.compare_table_metadata(current_table, schema_columns)

    return process_table(table, tables, variables, progress_window, compare,
                         variables.system_config.directories.metadata_dir,
                         progress_window.set_schema_progress if progress_window else None,
                         progress_window.set_schema_label if progress_window else None)


def check_tables_data(variables, tables, progress_window):
    """Method compares table's data.
    Returns (elapsed timedelta, {table: diff rows count})"""
    logger: logging.Logger = variables.sql_variables.logger
    if not tables:
        logger.warning('Tables list is empty, there is nothing to compare...')
        return timedelta(0), {}
    data_start_time = datetime.now(timezone.utc)
    if progress_window is not None:
        progress_window.set_comparing_title("Comparing data...")
    data_counts = {}
    for table in tables:
        data_counts[table] = check_table_data(table, tables, variables, progress_window)
    data_comparing_time = datetime.now(timezone.utc) - data_start_time
    logger.info(f'Comparing of data finished in {data_comparing_time}')
    if progress_window is not None:
        progress_window.set_data_label(f'Data successfully compared '
                                       f'in {data_comparing_time}...')
    return data_comparing_time, data_counts


def check_table_data(table, tables, variables, progress_window) -> int:
    """Method compares data in one proper table, returns diff rows count"""
    excluded_columns = variables.sql_variables.columns.excluded

    def compare(current_table):
        return variables.sql_variables.compare_data(current_table, excluded_columns)

    return process_table(table, tables, variables, progress_window, compare,
                         variables.system_config.directories.data_dir,
                         progress_window.set_data_progress if progress_window else None,
                         progress_window.set_data_label if progress_window else None)


def process_table(table, tables, variables, progress_window, compare, directory,
                  progress_setter, label_setter) -> int:
    """Common per-table pipeline: compare table, write diff, update progress.
    Returns count of differing rows"""  # pylint: disable=too-many-arguments,too-many-positional-arguments
    logger: logging.Logger = variables.sql_variables.logger
    result = compare(table)
    diff_wrote = write_to_file(result, table, directory, logger)
    completed = completed_percent(tables, table)
    if progress_window is not None:
        progress_setter(completed)
        label_setter(f'Processing of {table} table...')
        if diff_wrote:
            link = f'<a href={directory}{table}.html>{directory}{table}.html</a>'
            progress_window.set_result_label(f' Result of comparing wrote to {link}', True)
    logger.info(f'Checked table {table}, {completed}% of total tables')
    return len(result)


def completed_percent(tables, table) -> int:
    """Returns percent of processed tables, capped to 100"""
    position = tables.index(table) + 1
    completed = min(100, round(position * 100 / len(tables)))
    if position == len(tables):
        completed = 100
    return completed
