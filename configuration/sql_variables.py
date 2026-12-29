"""Module contains class with some sql-related data which would
be useful during comparing of databases"""

import logging
import threading
from datetime import datetime, timezone
from typing import List, Dict
from dataclasses import dataclass, field

from helpers import df_compare_helper, incremental_helper, schema_objects
from helpers.guards import LoggedSuppress
from helpers.sql_helper import SqlAlchemyHelper, SqlCredentials


@dataclass
class CompareOptions:
    """Optional key-based diff settings threaded through compare_data.

    Batch size, timeout and cancellation come from the engine caller;
    the rest configure the key, watermark and checksum modes
    (issues #107, #131)."""

    keys: object = None
    batch_size: object = None
    timeout_seconds: object = None
    cancel_event: threading.Event | None = None
    watermarks: object = None
    checksums: object = None
    marks_path: str = ""

    @property
    def is_cancelled(self):
        """Returns the cancellation predicate of the engine caller"""
        return self.cancel_event.is_set if self.cancel_event is not None else None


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

    def compare_data(self, table, excluded_columns=None, options=None) -> tuple[list, list]:
        """Method intended to compare data of two tables.
        Columns from excluded_columns are not taken into account.
        When key columns are configured for the table (issue #107),
        rows are classified by change type instead of the plain EXCEPT ALL.
        Incremental modes (issue #131): a table with a watermark column
        and a stored mark compares only rows newer than the mark; a table
        with checksums enabled and key columns first compares hash-bucket
        aggregates and runs the full comparison only over differing
        buckets. Returns (columns, difference rows)."""
        settings = options if options is not None else CompareOptions()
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
        key_columns = self.resolve_key_columns(table, columns, settings.keys)
        wm_column = self.resolve_watermark_column(table, columns, settings.watermarks)
        watermark = None
        if wm_column is not None:
            stored_mark = self._stored_watermark(table, settings.marks_path)
            if stored_mark is not None:
                watermark = (wm_column, stored_mark)
        rows, mark_hint = self._compare_data_rows(table, columns, key_columns, watermark, settings)
        if key_columns:
            columns = ["Change"] + columns
        if wm_column is not None:
            incremental_helper.update_mark(
                settings.marks_path,
                table,
                mark_hint if mark_hint is not None else self._max_watermark(table, wm_column),
                self.logger,
            )
        data_comparing_time = datetime.now(timezone.utc) - start_time
        self.logger.info(f"Table {table} checked, comparing finished in {data_comparing_time}")
        return columns, rows

    def _compare_data_rows(self, table, columns, key_columns, watermark, options) -> tuple:
        """Selects the comparison mode for one table (issue #131).

        Watermark mode (mark stored) wins over the checksum mode; the
        checksum mode requires key columns and falls back to the full
        comparison otherwise. Returns (rows, mark hint): the watermark
        mode returns the fresh mark it already fetched, other modes
        return None and the caller fetches the mark separately."""
        if watermark is not None:
            wm_column, stored_mark = watermark
            rows, new_mark = df_compare_helper.get_incremental_diff(
                df_compare_helper.DiffRun(
                    self.prod.credentials,
                    self.test.credentials,
                    table,
                    columns,
                    key_columns or [],
                    self.logger,
                ),
                wm_column,
                stored_mark,
                df_compare_helper.RunLimits(
                    batch_size=options.batch_size,
                    timeout_seconds=options.timeout_seconds,
                    is_cancelled=options.is_cancelled,
                ),
            )
            return rows, new_mark
        checksums_enabled = self.checksum_enabled(table, options.checksums)
        if checksums_enabled and not key_columns:
            self.logger.warning(
                "Checksums of table %s are enabled, but no key columns are "
                "configured, full comparison is used...",
                table,
            )
        if checksums_enabled and key_columns:
            buckets, ranges = df_compare_helper.get_differing_buckets(
                df_compare_helper.DiffRun(
                    self.prod.credentials,
                    self.test.credentials,
                    table,
                    columns,
                    key_columns,
                    self.logger,
                )
            )
            if not buckets:
                self.logger.info(
                    "Checksums of table %s are equal, full comparison is skipped...", table
                )
                return [], None
            return (
                df_compare_helper.get_bucket_diff(
                    df_compare_helper.DiffRun(
                        self.prod.credentials,
                        self.test.credentials,
                        table,
                        columns,
                        key_columns,
                        self.logger,
                    ),
                    ranges,
                    buckets,
                    df_compare_helper.RunLimits(
                        batch_size=options.batch_size,
                        timeout_seconds=options.timeout_seconds,
                        is_cancelled=options.is_cancelled,
                    ),
                ),
                None,
            )
        if key_columns:
            return (
                df_compare_helper.get_pk_tables_diff(
                    df_compare_helper.DiffRun(
                        self.prod.credentials,
                        self.test.credentials,
                        table,
                        columns,
                        key_columns,
                        self.logger,
                    ),
                    df_compare_helper.RunLimits(
                        batch_size=options.batch_size,
                        timeout_seconds=options.timeout_seconds,
                        is_cancelled=options.is_cancelled,
                    ),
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
        guard = LoggedSuppress(
            self.logger, f"Could not fetch watermark of table {table}", Exception
        )
        with guard:
            return df_compare_helper.max_watermark(self.prod.credentials, table, wm_column)
        return None

    def checksum_enabled(self, table: str, checksums) -> bool:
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
class Tables:
    """Class intended for included and excluded tables.

    All fields describe the composition state of one comparison run and
    belong together (issue #101 added inventory stores)."""

    included: Dict = field(default_factory=lambda: {})
    excluded: Dict = field(default_factory=lambda: {})
    hard_excluded: Dict = field(default_factory=lambda: {})
    structure_drift: Dict = field(default_factory=lambda: {})
    # Tables absent on one side, keyed by the side they are missing from
    # ('prod' / 'test'); inventory report keys stay 'missing_in_prod' etc.
    missing: Dict = field(default_factory=lambda: {})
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
