"""Module contains class with some sql-related data which would
be useful during comparing of databases"""

import logging
from datetime import datetime, timezone
from typing import List, Dict
from dataclasses import dataclass, field

from helpers import df_compare_helper, incremental_helper, schema_objects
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

    def compare_data(  # pylint: disable=too-many-locals
        self,
        table: str,
        excluded_columns=None,
        keys=None,
        batch_size=None,
        timeout_seconds=None,
        cancel_event=None,
        watermarks=None,
        checksums=None,
        marks_path=None,
    ) -> tuple[list, list]:
        # Key-based diff options (batch size, timeout, cancellation) are
        # threaded from the engine caller; extra parameters are deliberate.
        # pylint: disable=too-many-arguments,too-many-positional-arguments
        """Method intended to compare data of two tables.
        Columns from excluded_columns are not taken into account.
        When key columns are configured for the table (keys, issue #107),
        rows are classified by change type instead of the plain EXCEPT ALL.
        Incremental modes (issue #131): a table with a watermark column
        and a stored mark compares only rows newer than the mark; a table
        with checksums enabled and key columns first compares hash-bucket
        aggregates and runs the full comparison only over differing
        buckets. Returns (columns, difference rows)."""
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
        wm_column = self.resolve_watermark_column(table, columns, watermarks)
        stored_mark = self._stored_watermark(table, marks_path) if wm_column else None
        is_cancelled = cancel_event.is_set if cancel_event is not None else None
        rows, mark_hint = self._compare_data_rows(
            table,
            columns,
            key_columns,
            wm_column,
            stored_mark,
            checksums,
            batch_size,
            timeout_seconds,
            is_cancelled,
        )
        if key_columns:
            columns = ["Change"] + columns
        if wm_column is not None:
            incremental_helper.update_mark(
                marks_path,
                table,
                mark_hint if mark_hint is not None else self._max_watermark(table, wm_column),
                self.logger,
            )
        data_comparing_time = datetime.now(timezone.utc) - start_time
        self.logger.info(f"Table {table} checked, comparing finished in {data_comparing_time}")
        return columns, rows

    def _compare_data_rows(
        self,
        table: str,
        columns: list,
        key_columns: list | None,
        wm_column: str | None,
        stored_mark,
        checksums,
        batch_size,
        timeout_seconds,
        is_cancelled,
    ) -> tuple:
        # All diff options are threaded into one of the three modes below;
        # extra parameters are deliberate.
        # pylint: disable=too-many-arguments,too-many-positional-arguments
        """Selects the comparison mode for one table (issue #131).

        Watermark mode (mark stored) wins over the checksum mode; the
        checksum mode requires key columns and falls back to the full
        comparison otherwise. Returns (rows, mark hint): the watermark
        mode returns the fresh mark it already fetched, other modes
        return None and the caller fetches the mark separately."""
        if wm_column is not None and stored_mark is not None:
            rows, new_mark = df_compare_helper.get_incremental_diff(
                self.prod.credentials,
                self.test.credentials,
                table,
                columns,
                key_columns or [],
                wm_column,
                stored_mark,
                self.logger,
                batch_size=batch_size,
                timeout_seconds=timeout_seconds,
                is_cancelled=is_cancelled,
            )
            return rows, new_mark
        checksums_enabled = self._checksum_enabled(table, checksums)
        if checksums_enabled and not key_columns:
            self.logger.warning(
                "Checksums of table %s are enabled, but no key columns are "
                "configured, full comparison is used...",
                table,
            )
        if checksums_enabled and key_columns:
            buckets, ranges = df_compare_helper.get_differing_buckets(
                self.prod.credentials,
                self.test.credentials,
                table,
                columns,
                key_columns,
                self.logger,
            )
            if not buckets:
                self.logger.info(
                    "Checksums of table %s are equal, full comparison is skipped...", table
                )
                return [], None
            return (
                df_compare_helper.get_bucket_diff(
                    self.prod.credentials,
                    self.test.credentials,
                    table,
                    columns,
                    key_columns,
                    ranges,
                    buckets,
                    self.logger,
                    batch_size=batch_size,
                    timeout_seconds=timeout_seconds,
                    is_cancelled=is_cancelled,
                ),
                None,
            )
        if key_columns:
            return (
                df_compare_helper.get_pk_tables_diff(
                    self.prod.credentials,
                    self.test.credentials,
                    table,
                    columns,
                    key_columns,
                    self.logger,
                    batch_size=batch_size,
                    timeout_seconds=timeout_seconds,
                    is_cancelled=is_cancelled,
                ),
                None,
            )
        return (
            df_compare_helper.get_tables_diff(
                self.prod.credentials, self.test.credentials, table, columns, self.logger
            ),
            None,
        )

    def _stored_watermark(self, table: str, marks_path):
        """Loads the stored watermark mark of the table (#131)"""
        if not marks_path:
            return None
        return incremental_helper.load_marks(marks_path, self.logger).get(table)

    def _max_watermark(self, table: str, wm_column: str):
        """Fetches the current watermark value from prod for mark update (#131)"""
        try:
            return df_compare_helper.max_watermark(self.prod.credentials, table, wm_column)
        except Exception as err:  # pylint: disable=broad-exception-caught
            self.logger.warning("Could not fetch watermark of table %s: %s", table, err)
            return None

    def _checksum_enabled(self, table: str, checksums) -> bool:
        """Checksum mode switch per table; the 'default' entry applies
        unless the table has its own (issue #131)"""
        if not isinstance(checksums, dict):
            return False
        configured = checksums.get(table)
        if configured is None:
            configured = checksums.get("default")
        return configured is True

    def resolve_watermark_column(self, table: str, columns: list, watermarks) -> str | None:
        """Resolves the watermark column for the incremental comparison (#131).

        watermarks maps a table name to its watermark column; the 'default'
        entry applies to every table unless the table has its own. The
        column must be comparable, otherwise the table falls back to the
        full comparison with a warning."""
        if not isinstance(watermarks, dict):
            return None
        configured = watermarks.get(table)
        if configured is None:
            configured = watermarks.get("default")
        if not isinstance(configured, str) or not configured:
            return None
        if configured not in columns:
            self.logger.warning(
                "Watermark column %s is not comparable for table %s, "
                "the table is compared fully...",
                configured,
                table,
            )
            return None
        return configured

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
