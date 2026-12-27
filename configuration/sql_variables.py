"""Module contains class with some sql-related data which would
be useful during comparing of databases"""

import logging
from datetime import datetime, timezone
from typing import List, Dict
from dataclasses import dataclass, field

from helpers import df_compare_helper, schema_objects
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

    def compare_table_schema(self, table, columns, kinds):
        """Compares columns plus the requested schema object kinds (issue #129).

        kinds is a list drawn from ('indexes', 'constraints', 'triggers');
        the returned SchemaDiffResult always carries the legacy 'columns'
        entry shaped like compare_table_metadata."""
        kinds_result = {"columns": self.compare_table_metadata(table, columns)}
        for kind in kinds:
            kinds_result[kind] = schema_objects.get_schema_objects_diff(
                self.prod, self.test, table, kind, self.logger
            )
        return schema_objects.SchemaDiffResult(kinds_result)

    def compare_views(self):
        """Compares views of the two databases (issue #129).

        Views belong to the database, not to a table, so they are compared
        once per run, not per table."""
        return schema_objects.get_views_diff(self.prod, self.test, self.logger)

    def compare_data(
        self,
        table: str,
        excluded_columns=None,
        keys=None,
        batch_size=None,
        timeout_seconds=None,
        cancel_event=None,
    ) -> tuple[list, list]:
        # Key-based diff options (batch size, timeout, cancellation) are
        # threaded from the engine caller; extra parameters are deliberate.
        # pylint: disable=too-many-arguments,too-many-positional-arguments
        """Method intended to compare data of two tables.
        Columns from excluded_columns are not taken into account.
        When key columns are configured for the table (keys, issue #107),
        rows are classified by change type instead of the plain EXCEPT ALL.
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
        key_columns = self.resolve_key_columns(table, columns, keys)
        if key_columns:
            rows = df_compare_helper.get_pk_tables_diff(
                self.prod.credentials,
                self.test.credentials,
                table,
                columns,
                key_columns,
                self.logger,
                batch_size=batch_size,
                timeout_seconds=timeout_seconds,
                is_cancelled=cancel_event.is_set if cancel_event is not None else None,
            )
            columns = ["Change"] + columns
        else:
            rows = df_compare_helper.get_tables_diff(
                self.prod.credentials, self.test.credentials, table, columns, self.logger
            )
        data_comparing_time = datetime.now(timezone.utc) - start_time
        self.logger.info(f"Table {table} checked, comparing finished in {data_comparing_time}")
        return columns, rows

    def resolve_key_columns(self, table: str, columns: list, keys) -> list | None:
        """Resolves key columns for the key-based comparison (issue #107).

        keys maps a table name to its key columns; the 'default' entry
        applies to every table unless the table has its own entry. Columns
        missing from the comparable list are dropped with a warning. Returns
        None (plain EXCEPT ALL fallback) when keys are not configured or
        nothing applicable remains."""
        if not isinstance(keys, dict):
            return None
        configured = keys.get(table)
        if configured is None:
            configured = keys.get("default")
        if not isinstance(configured, list) or not configured:
            return None
        key_columns = [column for column in configured if column in columns]
        missing = [column for column in configured if column not in columns]
        if missing:
            self.logger.warning(
                "Key columns %s are not comparable for table %s, "
                "they are dropped from the key list...",
                ", ".join(str(column) for column in missing),
                table,
            )
        if not key_columns:
            self.logger.warning(
                "No applicable key columns for table %s, "
                "falling back to the plain difference...",
                table,
            )
            return None
        return key_columns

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
