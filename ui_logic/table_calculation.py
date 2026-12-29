"""Module contains implementation of TableCalculation class, intended
for calculating table lists"""

from typing import Dict, List

from configuration.sql_variables import SqlVariables
from configuration.variables import Variables


class TableCalculation:
    """Class intended for calculating different table lists"""

    def __init__(self, variables: Variables):
        self.sql_variables: SqlVariables = variables.sql_variables
        self.logger = variables.logger

    def calculate_table_list(self) -> Dict:
        """Method calculates of tables, which exists in both databases"""
        prod = self.sql_variables.prod
        test = self.sql_variables.test
        tables = self.sql_variables.tables.all
        if all([prod.tables, test.tables]):
            tables = self.get_common_tables(prod.tables, test.tables)
        return tables

    def get_common_tables(self, prod, test) -> Dict:
        """Returns dictionary of common tables with columns.

        Composition is stored for the inventory report (#101): prod-only
        tables go to tables.missing['test'], test-only — to missing['prod']."""
        prod_tables = set(prod.keys())
        test_tables = set(test.keys())
        self.sql_variables.tables.missing["test"] = self.find_unique_tables(
            prod_tables, test_tables, self.sql_variables.prod
        )
        self.sql_variables.tables.missing["prod"] = self.find_unique_tables(
            test_tables, prod_tables, self.sql_variables.test
        )
        common_tables = {}
        for table in list(prod_tables & test_tables):
            common_tables.update({table: prod.get(table)})
        return common_tables

    def find_unique_tables(self, first, second, instance) -> List:
        """Calculates unique tables for first instance, logs and returns them sorted"""
        unique = sorted(first - second)
        if unique:
            host = instance.credentials.host
            base = instance.credentials.base
            self.logger.warning(
                f"There is some unique tables for {host}:{base} - "
                f'{", ".join(unique)} excluded from any comparing'
            )
        return unique

    def calculate_includes_excludes(self) -> None:
        """Calculates included and excluded tables"""
        if self.sql_variables.tables.included:
            self.validate_included_tables()
        else:
            self.fulfill_include_tables()
        self.calculate_excluded_columns()

    def validate_included_tables(self) -> None:
        """Drops included tables missing from reflection (config typos, E7).
        Explicitly included tables stay in comparing by user request, but
        their structure drift is recorded for the inventory (#101)."""
        tables = self.sql_variables.tables
        known = list(tables.included)
        for table in known:
            if table not in tables.all:
                self.logger.warning(
                    "Included table %s is not present in the compared databases, "
                    "dropped from the comparing list",
                    table,
                )
                tables.included.pop(table)
                continue
            tables.included[table] = tables.all.get(table)
            self.record_structure_drift(table)

    def record_structure_drift(self, table) -> None:
        """Records structure drift of an explicitly included table (#101):
        the table is compared anyway, but the inventory must show the drift."""
        prod = self.sql_variables.prod
        test = self.sql_variables.test
        if prod.tables.get(table) == test.tables.get(table):
            return
        reason = self.get_hard_excluded_reason(table, prod, test)
        self.sql_variables.tables.structure_drift.update({table: reason})
        self.logger.warning(
            f"Table {table} has different structures between databases; "
            f"it is included explicitly and will be compared anyway"
        )

    def fulfill_include_tables(self) -> None:
        """Fulfills included_tables variable.
        Tables present in excluded are never auto-included."""
        prod = self.sql_variables.prod
        test = self.sql_variables.test
        tables = self.sql_variables.tables.all
        for table in tables:
            if table in self.sql_variables.tables.excluded:
                continue
            prod_columns = prod.tables.get(table)
            test_columns = test.tables.get(table)
            if prod_columns == test_columns:
                if table not in self.sql_variables.tables.included:
                    self.sql_variables.tables.included.update({table: prod_columns})
            else:
                reason = self.get_hard_excluded_reason(table, prod, test)
                self.sql_variables.tables.hard_excluded.update({table: reason})
                self.logger.warning(
                    f"Table {table} was added to hard_excluded "
                    f"with reason: {reason}"
                    f"tables and excluded from comparing"
                )
                if table in self.sql_variables.tables.included.keys():
                    self.sql_variables.tables.included.pop(table)

    def get_hard_excluded_reason(self, table, prod, test) -> str:
        """Returns reason for hard excluding of some table with different columns for same
        named tables in different databases"""
        prod_columns = prod.tables.get(table)
        test_columns = test.tables.get(table)
        prod_reason = self.unique_table_columns(table, prod_columns, test_columns, prod.credentials)
        test_reason = self.unique_table_columns(table, test_columns, prod_columns, test.credentials)
        reason = self.get_reason(prod_reason, test_reason)
        self.logger.error(f"There is different columns for table {table}.")
        return reason

    def unique_table_columns(self, table, first, second, credentials) -> str:
        """Returns reason of excluding some table from comparing"""
        unique_columns = set(first) - set(second)
        if unique_columns:
            host = credentials.host
            base = credentials.base
            message = (
                f"Uniq columns for table {table} on " f"{host}:{base} - {','.join(unique_columns)}"
            )
            self.logger.info(message)
            return message
        return ""

    def get_tables_dict(self, table_list) -> Dict:
        """Returns included tables dict"""
        result = {}
        prod_tables = self.sql_variables.prod.tables
        for table in table_list:
            result.update({table: prod_tables.get(table)})
        return result

    @staticmethod
    def get_reason(prod, test) -> str:
        """Returns reason of hard excluding some table"""
        reason = []
        if prod:
            reason.append(prod)
        if test:
            reason.append(test)
        return ",".join(reason)

    def calculate_excluded_columns(self) -> None:
        """Method calculates list of excluded column"""
        for table in self.sql_variables.tables.all:
            if table in self.sql_variables.tables.excluded:
                columns = self.sql_variables.tables.all.get(table, [])
                for column in columns:
                    excluded_columns = self.sql_variables.columns.excluded
                    if column not in excluded_columns:
                        excluded_columns.append(f"{table}.{column}")
        self.sql_variables.columns.excluded.sort()
