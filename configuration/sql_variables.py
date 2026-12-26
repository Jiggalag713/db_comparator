"""Module contains class with some sql-related data which would
be useful during comparing of databases"""

import logging
from datetime import datetime, timezone
from typing import List, Dict
from dataclasses import dataclass, field

from helpers import df_compare_helper
from helpers.sql_helper import SqlAlchemyHelper, SqlCredentials


class SqlVariables:
    """Class contains some sql-related data which would be useful during comparing of databases"""

    def __init__(self, logger):
        self.prod: SqlAlchemyHelper = SqlAlchemyHelper(SqlCredentials(), logger)
        self.test: SqlAlchemyHelper = SqlAlchemyHelper(SqlCredentials(), logger)
        self.tables = Tables()
        self.columns = Columns()
        self.logger: logging.Logger = logger

    def compare_table_metadata(self, table, columns) -> tuple[list, list]:
        """Method intended to compare metadata of two tables.
        Returns (column names, metadata difference rows)."""
        start_time = datetime.now(timezone.utc)
        self.logger.info(f"Compare schema for table {table}...")
        if not columns:
            self.logger.warning(
                "Schema column list is empty for table %s, metadata is not compared", table
            )
            return [], []
        names, diff_rows = df_compare_helper.get_schema_diff(
            self.prod, self.test, table, columns, self.logger
        )
        schema_comparing_time = datetime.now(timezone.utc) - start_time
        self.logger.debug(f"Schema of table {table} compared in {schema_comparing_time}")
        return names, diff_rows

    def compare_data(self, table: str, excluded_columns=None) -> tuple[list, list]:
        """Method intended to compare data of two tables.
        Columns from excluded_columns are not taken into account.
        Returns (columns, difference rows)."""
        start_time = datetime.now(timezone.utc)
        self.logger.info(f"Table {table} processing started now...")
        if self.prod.engine is None or self.test.engine is None:
            self.logger.error(
                "Engine is not created for one of instances, " "table %s data is not compared...",
                table,
            )
            return [], []
        excluded = self.get_table_excluded_columns(table, excluded_columns)
        columns = [
            column for column in self.tables.all.get(table, []) or [] if column not in excluded
        ]
        if not columns:
            self.logger.warning(
                "No comparable columns for table %s, data is not compared...", table
            )
            return [], []
        rows = df_compare_helper.get_tables_diff(
            self.prod.credentials, self.test.credentials, table, columns, self.logger
        )
        data_comparing_time = datetime.now(timezone.utc) - start_time
        self.logger.info(f"Table {table} checked, comparing finished in {data_comparing_time}")
        return columns, rows

    @staticmethod
    def get_table_excluded_columns(table, excluded_columns) -> List[str]:
        """Filters global excluded columns list for the given table.
        Entries may be 'table.column' (applied to that table only)
        or bare 'column' (applied to every table)."""
        if not excluded_columns:
            return []
        result = []
        for column in excluded_columns:
            if "." in str(column):
                prefix, name = str(column).split(".", 1)
                if prefix == table:
                    result.append(name)
            else:
                result.append(str(column))
        return result


@dataclass
class Tables:  # pylint: disable=too-many-instance-attributes
    """Class intended for included and excluded tables.

    All fields describe the composition state of one comparison run and
    belong together (issue #101 added inventory stores)."""

    included: Dict = field(default_factory=lambda: {})
    excluded: Dict = field(default_factory=lambda: {})
    hard_excluded: Dict = field(default_factory=lambda: {})
    structure_drift: Dict = field(default_factory=lambda: {})
    missing_in_prod: List = field(default_factory=lambda: [])
    missing_in_test: List = field(default_factory=lambda: [])
    all: Dict = field(default_factory=lambda: {})
    to_compare: List = field(default_factory=lambda: [])

    def get_compare(self) -> List[str]:
        """Calculates list of tables to compare.
        Excluded tables take precedence over included ones."""
        if self.included:
            self.to_compare = [table for table in self.included if table not in self.excluded]
        elif self.excluded:
            tables: List = []
            for table in self.all:
                if table not in self.excluded:
                    tables.append(table)
            self.to_compare = tables
        else:
            self.to_compare = list(self.all.keys())
        if self.hard_excluded:
            for table in self.hard_excluded:
                if table in self.to_compare:
                    self.to_compare.remove(table)
        return self.to_compare


@dataclass
class Columns:
    """Class intended for included and excluded columns"""

    excluded: List = field(default_factory=lambda: [])
    included: List = field(default_factory=lambda: [])
