"""Module intended to store logic, worked on advanced settings window"""

import logging
from typing import Any

from sqlalchemy import engine, inspect
from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import QApplication, QLineEdit, QMessageBox

from configuration.default_variables import DefaultValues
from configuration.advanced_ui_config import UIElements
from configuration.localization import tr
from custom_ui_elements.clickable_item_view import ClickableItemsView
from helpers.guards import LoggedSuppress
from helpers.sql_helper import SqlCredentials, SqlAlchemyHelper


class AdvancedWindowLogic:
    """Class intended to store logic, worked on advanced settings window"""

    def __init__(self, advanced_window, main_ui, config):
        self.advanced_window = advanced_window
        self.main_ui: UIElements = main_ui
        self.system_config = config.variables.system_config
        self.variables = config.variables
        self.default_values: DefaultValues = config.variables.default_values
        self.logger: logging.Logger = config.logger

    def ok_pressed(self) -> None:
        """Method saves values on advanced settings window when OK button pressed"""
        logging_level = self.main_ui.combo_boxes.currentText()
        self.system_config.logging_level = self.set_logging_level(logging_level)
        constants = self.default_values.constants
        for key in (
            "comparing_step",
            "depth_report_check",
            "retry_attempts",
            "table_timeout",
            "strings_amount",
        ):
            raw_value = getattr(self.main_ui.line_edits, key).text()
            constants.update({key: self.parse_int(raw_value, constants, key)})
        schema_columns = self.main_ui.line_edits.schema_columns.text().split(",")
        self.default_values.schema.selected = [
            column.strip() for column in schema_columns if column.strip()
        ]
        path_to_logs = self.main_ui.line_edits.path_to_logs.text()
        self.system_config.path_to_logs = path_to_logs
        self.advanced_window.close()

    def parse_int(self, value, store, key) -> int:
        """Safely converts text to int, keeps previous value on failure"""
        try:
            return int(value)
        except (TypeError, ValueError):
            self.logger.warning(
                f"Invalid numeric value {value!r} for {key}, " f"previous value kept..."
            )
            previous = store.get(key)
            return previous if isinstance(previous, int) else 0

    @staticmethod
    def set_logging_level(current_level: str) -> int:
        """Method gets text logging level, transform it to logging format and returns it"""
        logging_levels = {
            "NOTSET": logging.NOTSET,
            "DEBUG": logging.DEBUG,
            "INFO": logging.INFO,
            "WARNING": logging.WARNING,
            "WARN": logging.WARN,
            "ERROR": logging.ERROR,
            "CRITICAL": logging.CRITICAL,
        }
        return logging_levels.get(current_level, 10)

    def cancel_pressed(self) -> None:
        """Method worked when cancel button pressed"""
        self.advanced_window.close()

    def set_default(self) -> None:
        """Method set default values on advanced settings window"""
        default_values = DefaultValues()
        self.main_ui.combo_boxes.setCurrentIndex(4)
        mapping = [
            (
                self.main_ui.line_edits.comparing_step,
                default_values.constants.get("comparing_step"),
            ),
            (
                self.main_ui.line_edits.depth_report_check,
                default_values.constants.get("depth_report_check"),
            ),
            (
                self.main_ui.line_edits.schema_columns,
                ",".join(default_values.schema.selected),
            ),
            (
                self.main_ui.line_edits.retry_attempts,
                default_values.constants.get("retry_attempts"),
            ),
            (self.main_ui.line_edits.table_timeout, default_values.constants.get("table_timeout")),
            (
                self.main_ui.line_edits.strings_amount,
                default_values.constants.get("strings_amount"),
            ),
            (self.main_ui.line_edits.path_to_logs, self.system_config.path_to_logs),
        ]
        for item in mapping:
            self.set_default_value(*item)

    @staticmethod
    def set_default_value(element: QLineEdit, value: Any):
        """Method set given value in given lineedit"""
        element.setText(str(value))
        element.setCursorPosition(0)

    def set_schema_columns(self):
        """Sets schema columns"""
        if not self.default_values.schema.columns:
            QApplication.setOverrideCursor(Qt.WaitCursor)  # type: ignore[attr-defined]
            guard = LoggedSuppress(
                self.logger, "Could not load information_schema columns", Exception
            )
            try:
                with guard:
                    self.default_values.schema.columns = self.get_schema_columns()
            finally:
                QApplication.restoreOverrideCursor()
            if guard.failed():
                QMessageBox.warning(
                    self.advanced_window,
                    "db_comparator",
                    tr("Could not load schema columns, see logs"),
                )
                return
        if self.default_values.schema.selected:
            selected_schema_columns = self.default_values.schema.selected
        else:
            selected_schema_columns = self.default_values.schema.columns
        schema_columns = ClickableItemsView(
            self.default_values.schema.columns, selected_schema_columns
        )
        schema_columns.exec_()
        selected_items_text = ",".join(schema_columns.selected_items)
        self.main_ui.line_edits.schema_columns.setText(selected_items_text)
        self.default_values.schema.selected = schema_columns.selected_items
        tooltip_text = self.main_ui.line_edits.schema_columns.text().replace(",", ",\n")
        self.main_ui.line_edits.schema_columns.setToolTip(tooltip_text)

    def get_schema_columns(self):
        """Returns full list of columns of information_schema for schema comparing.
        Uses inspector reflection so both MySQL and PostgreSQL dialects work (U3)."""
        creds = self.variables.sql_variables.prod.credentials
        info_schema_creds = SqlCredentials(
            host=creds.host,
            port=creds.port,
            user=creds.user,
            password=creds.password,
            base="information_schema",
            engine=creds.engine,
        )
        sql_engine = SqlAlchemyHelper(info_schema_creds, self.logger).engine
        columns = []
        if isinstance(sql_engine, engine.Engine):
            inspector = inspect(sql_engine)
            for item in inspector.get_columns("columns", schema="information_schema"):
                columns.append(item["name"])
        return columns
