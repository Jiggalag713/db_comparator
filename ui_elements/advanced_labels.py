"""Module intended for storing Labels class, which contains labels
from advanced settings window"""

from typing import Dict

from PyQt5.QtWidgets import QLabel

from configuration.localization import tr


class Labels:
    """Class, which contains labels
    from advanced settings window"""

    def __init__(self):
        self.text_labels: Dict[str, QLabel] = {
            "logging_level_label": QLabel(tr("Logging level")),
            "schema_columns_label": QLabel(tr("Schema columns")),
            "path_to_logs_label": QLabel(tr("Path to logs")),
        }
        self.number_labels: Dict[str, QLabel] = {
            "comparing_step_label": QLabel(tr("Comparing step")),
            "depth_report_check_label": QLabel(tr("Days in past")),
            "retry_attempts_label": QLabel(tr("Retry attempts")),
            "table_timeout_label": QLabel(tr("Timeout for single table, min")),
            "strings_amount_label": QLabel(tr("Amount of stored uniq strings")),
        }

    def retranslate(self) -> None:
        """Re-sets label texts and tooltips from the current language"""
        texts = (
            ("logging_level_label", "Logging level"),
            ("schema_columns_label", "Schema columns"),
            ("path_to_logs_label", "Path to logs"),
            ("comparing_step_label", "Comparing step"),
            ("depth_report_check_label", "Days in past"),
            ("retry_attempts_label", "Retry attempts"),
            ("table_timeout_label", "Timeout for single table, min"),
            ("strings_amount_label", "Amount of stored uniq strings"),
        )
        for key, english in texts:
            label = self.text_labels.get(key) or self.number_labels.get(key)
            if isinstance(label, QLabel):
                label.setText(tr(english))
        self.set_text_labels_tooltips()
        self.set_number_labels_tooltips()

    def set_text_labels_tooltips(self) -> None:
        """Method sets tooltips to text labels on advanced setting window"""
        logging_level_label = self.text_labels.get("logging_level_label")
        if isinstance(logging_level_label, QLabel):
            logging_level_label.setToolTip(
                tr("Messages with this label and higher " "will be written to logs")
            )
        schema_columns_label = self.text_labels.get("schema_columns_label")
        if isinstance(schema_columns_label, QLabel):
            schema_columns_label.setToolTip(
                tr(
                    "List of columns, which should be compared "
                    "during schema comparing\n" + "Do not touch this value if you not sure!"
                )
            )
        path_to_logs_label = self.text_labels.get("path_to_logs_label")
        if isinstance(path_to_logs_label, QLabel):
            path_to_logs_label.setToolTip(tr("Path, where log file should be created"))

    def set_number_labels_tooltips(self) -> None:
        """Method sets tooltips to number labels on advanced setting window"""
        comparing_step_label = self.number_labels.get("comparing_step_label")
        if isinstance(comparing_step_label, QLabel):
            comparing_step_label.setToolTip(
                tr(
                    "Max amount of records which should be "
                    "requested in single sql-query\n"
                    "Do not touch this value if you not sure!"
                )
            )
        depth_report_check_label = self.number_labels.get("depth_report_check_label")
        if isinstance(depth_report_check_label, QLabel):
            depth_report_check_label.setToolTip(
                tr("Amount of days in past, which should " "be compared in case of report tables")
            )
        retry_attempts_label = self.number_labels.get("retry_attempts_label")
        if isinstance(retry_attempts_label, QLabel):
            retry_attempts_label.setToolTip(
                tr("Amount of attempts for reconnecting to dbs in " "case of connection lost error")
            )
        table_timeout_label = self.number_labels.get("table_timeout_label")
        if isinstance(table_timeout_label, QLabel):
            table_timeout_label.setToolTip(tr("Timeout in minutes for checking any single table"))
        strings_amount_label = self.number_labels.get("strings_amount_label")
        if isinstance(strings_amount_label, QLabel):
            strings_amount_label.setToolTip(
                tr(
                    "Maximum amount of uniques for single table.\n"
                    "When amount of uniques exceeds this threshold, "
                    "checking of this table\n will be interrupted, "
                    "and uniques will be stored in a file in \n"
                    "the application results directory"
                )
            )
