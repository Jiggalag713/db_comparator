"""Module intended to store line edits for advanced settings window"""

from types import SimpleNamespace

from PyQt5.QtWidgets import QLineEdit

from configuration.localization import tr
from custom_ui_elements.clickable_lineedit import ClickableLineEdit


def apply_tooltips(line_edits) -> None:
    """Sets tooltips to line edits on advanced settings window"""
    line_edits.comparing_step.setToolTip(
        tr(
            "How much records should be compared in one iteration.\n"
            "Parameter may affects performance."
        )
    )
    line_edits.depth_report_check.setToolTip(
        tr("How many days in past will be compared in case of \n" "comparing reports")
    )
    line_edits.schema_columns.setToolTip(
        tr("Columns, which will be compared during schema comparing")
    )
    line_edits.retry_attempts.setToolTip(tr("Retry attempts in case of some errors."))
    line_edits.path_to_logs.setToolTip(tr("Where comparator logs will be stored"))
    line_edits.table_timeout.setToolTip(
        tr("Stop comparing table if time of comparing " "more than this timeout")
    )
    line_edits.strings_amount.setToolTip(
        tr(
            "If amount of different records more than this "
            "threshold, another unique \n records will not "
            "be stored in result file"
        )
    )


def make_line_edits():
    """Returns the advanced settings window line edits (#148)"""
    line_edits = SimpleNamespace(
        comparing_step=QLineEdit(),
        depth_report_check=QLineEdit(),
        schema_columns=ClickableLineEdit(),
        retry_attempts=QLineEdit(),
        path_to_logs=QLineEdit(),
        table_timeout=QLineEdit(),
        strings_amount=QLineEdit(),
    )
    apply_tooltips(line_edits)
    return line_edits
