"""Module contains class with some sql-related data which would
be useful during comparing of databases"""
import logging
from datetime import datetime, timezone
from typing import List, Dict
from dataclasses import dataclass, field

import pandas as pd  # type: ignore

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

    def compare_table_metadata(self, table, columns) -> pd.DataFrame:
        """Method intended to compare metadata of two tables"""
        start_time = datetime.now(timezone.utc)
        self.logger.info(f"Compare schema for table {table}...")
        diff_df = df_compare_helper.get_metadata_dataframe_diff(self.prod, self.test,
                                                                table, columns, self.logger)
        schema_comparing_time = datetime.now(timezone.utc) - start_time
        self.logger.debug(f"Schema of table {table} compared in {schema_comparing_time}")
        return diff_df

    def compare_data(self, table: str, excluded_columns=None) -> pd.DataFrame:
        """Method intended to compare data of two tables.
        Columns from excluded_columns are not taken into account."""
        start_time = datetime.now(timezone.utc)
        self.logger.info(f"Table {table} processing started now...")
        if self.prod.engine is None or self.test.engine is None:
            self.logger.error('Engine is not created for one of instances, '
                              'table %s data is not compared...', table)
            return pd.DataFrame()
        excluded = self.get_table_excluded_columns(table, excluded_columns)
        prod_data = df_compare_helper.get_table_data_dataframe(table,
                                                               self.prod.engine,
                                                               self.logger, excluded)
        test_data = df_compare_helper.get_table_data_dataframe(table,
                                                               self.test.engine,
                                                               self.logger, excluded)
        result = df_compare_helper.get_dataframes_diff(prod_data, test_data, self.logger)
        data_comparing_time = datetime.now(timezone.utc) - start_time
        self.logger.info(f'Table {table} checked, comparing finished in {data_comparing_time}')
        return result

    @staticmethod
    def get_table_excluded_columns(table, excluded_columns) -> List[str]:
        """Filters global excluded columns list for the given table.
        Entries may be 'table.column' (applied to that table only)
        or bare 'column' (applied to every table)."""
        if not excluded_columns:
            return []
        result = []
        for column in excluded_columns:
            if '.' in str(column):
                prefix, name = str(column).split('.', 1)
                if prefix == table:
                    result.append(name)
            else:
                result.append(str(column))
        return result


@dataclass
class Tables:
    """Class intended for included and excluded tables"""
    included: Dict = field(default_factory=lambda: {})
    excluded: Dict = field(default_factory=lambda: {})
    hard_excluded: Dict = field(default_factory=lambda: {})
    all: Dict = field(default_factory=lambda: {})
    to_compare: List = field(default_factory=lambda: [])

    def get_compare(self) -> List[str]:
        """Calculates list of tables to compare.
        Excluded tables take precedence over included ones."""
        if self.included:
            self.to_compare = [table for table in self.included
                               if table not in self.excluded]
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
