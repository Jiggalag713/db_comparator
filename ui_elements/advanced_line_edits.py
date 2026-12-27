"""Module intended to store of LineEdits class for advanced settings window"""

from PyQt5.QtWidgets import QLineEdit

from configuration.localization import tr
from custom_ui_elements.clickable_lineedit import ClickableLineEdit


class LineEdits:  # pylint: disable=too-few-public-methods
    """Class stored line edits for advanced settings window"""

    def __init__(self):
        self.comparing_step: QLineEdit = QLineEdit()
        self.depth_report_check: QLineEdit = QLineEdit()
        self.schema_columns: ClickableLineEdit = ClickableLineEdit()
        self.retry_attempts: QLineEdit = QLineEdit()
        self.path_to_logs: QLineEdit = QLineEdit()
        self.table_timeout: QLineEdit = QLineEdit()
        self.strings_amount: QLineEdit = QLineEdit()
        self.set_tooltip()

        # set tooltips

    def set_tooltip(self) -> None:
        """Methods sets tooltips to line edits on advanced settings window"""
        self.comparing_step.setToolTip(
            tr(
                "How much records should be compared in one iteration.\n"
                "Parameter may affects performance."
            )
        )
        self.depth_report_check.setToolTip(
            tr("How many days in past will be compared in case of \n" "comparing reports")
        )
        self.schema_columns.setToolTip(
            tr("Columns, which will be compared during schema comparing")
        )
        self.retry_attempts.setToolTip(tr("Retry attempts in case of some errors."))
        self.path_to_logs.setToolTip(tr("Where comparator logs will be stored"))
        self.table_timeout.setToolTip(
            tr("Stop comparing table if time of comparing " "more than this timeout")
        )
        self.strings_amount.setToolTip(
            tr(
                "If amount of different records more than this "
                "threshold, another unique \n records will not "
                "be stored in result file"
            )
        )
