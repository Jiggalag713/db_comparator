"""Stores logic for comparing"""
import logging

from datetime import datetime, timedelta, timezone

from helpers.helper import write_to_file


def start(variables, progress_window=None) -> None:
    """Starts headless comparing"""
    logger: logging.Logger = variables.sql_variables.logger
    tables = variables.sql_variables.tables.get_compare()
    check_schema = variables.default_values.checks_customization.get('check_schema')
    if check_schema:
        metadata_comparing_time = check_tables_metadata(variables, tables, progress_window)
    else:
        logger.info("Schema checking disabled...")
        metadata_comparing_time = timedelta(0)
    data_comparing_time = check_tables_data(variables, tables, progress_window)
    logger.info(f"Comparing task finished takes {metadata_comparing_time + data_comparing_time}")


def check_tables_metadata(variables, tables, progress_window):
    """Method compares table's metadata"""
    logger: logging.Logger = variables.sql_variables.logger
    if not tables:
        logger.warning('Tables list is empty, there is nothing to compare...')
        return timedelta(0)
    schema_start_time = datetime.now(timezone.utc)
    if progress_window is not None:
        progress_window.set_comparing_title("Comparing metadata...")
    for table in tables:
        check_table_metadata(table, tables, variables, progress_window)
    schema_comparing_time = datetime.now(timezone.utc) - schema_start_time
    logger.info(f'Comparing of schemas finished in {schema_comparing_time}')
    if progress_window is not None:
        progress_window.set_schema_label(f'Schemas successfully compared '
                                         f'in {schema_comparing_time}...')
    return schema_comparing_time


def check_table_metadata(table, tables, variables, progress_window):
    """Method compares metadata of one proper table"""
    schema_columns = variables.default_values.selected_schema_columns

    def compare(current_table):
        return variables.sql_variables.compare_table_metadata(current_table, schema_columns)

    process_table(table, tables, variables, progress_window, compare,
                  variables.system_config.directories.metadata_dir,
                  progress_window.set_schema_progress if progress_window else None,
                  progress_window.set_schema_label if progress_window else None)


def check_tables_data(variables, tables, progress_window):
    """Method compares table's data"""
    logger: logging.Logger = variables.sql_variables.logger
    if not tables:
        logger.warning('Tables list is empty, there is nothing to compare...')
        return timedelta(0)
    data_start_time = datetime.now(timezone.utc)
    if progress_window is not None:
        progress_window.set_comparing_title("Comparing data...")
    for table in tables:
        check_table_data(table, tables, variables, progress_window)
    data_comparing_time = datetime.now(timezone.utc) - data_start_time
    logger.info(f'Comparing of data finished in {data_comparing_time}')
    if progress_window is not None:
        progress_window.set_data_label(f'Data successfully compared '
                                       f'in {data_comparing_time}...')
    return data_comparing_time


def check_table_data(table, tables, variables, progress_window):
    """Method compares data in one proper table"""
    excluded_columns = variables.sql_variables.columns.excluded

    def compare(current_table):
        return variables.sql_variables.compare_data(current_table, excluded_columns)

    process_table(table, tables, variables, progress_window, compare,
                  variables.system_config.directories.data_dir,
                  progress_window.set_data_progress if progress_window else None,
                  progress_window.set_data_label if progress_window else None)


def process_table(table, tables, variables, progress_window, compare, directory,
                  progress_setter, label_setter) -> None:
    """Common per-table pipeline: compare table, write diff, update progress"""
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


def completed_percent(tables, table) -> int:
    """Returns percent of processed tables, capped to 100"""
    position = tables.index(table) + 1
    completed = min(100, round(position * 100 / len(tables)))
    if position == len(tables):
        completed = 100
    return completed
