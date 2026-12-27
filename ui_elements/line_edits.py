"""Module intended to store LineEdits class for main window"""

from PyQt5.QtWidgets import QComboBox, QLineEdit

from configuration.localization import tr
from custom_ui_elements.clickable_lineedit import ClickableLineEdit
from helpers.helper import max_parallel_workers


class LineEdits:
    """Class intended for line edits of main window"""

    def __init__(self):
        self.prod: SqlLineEdits = SqlLineEdits()
        self.test: SqlLineEdits = SqlLineEdits()
        self.excluded_tables: ClickableLineEdit = ClickableLineEdit()
        self.included_tables: ClickableLineEdit = ClickableLineEdit()
        self.excluded_columns: ClickableLineEdit = ClickableLineEdit()
        self.workers: QComboBox = QComboBox()
        for value in range(1, max_parallel_workers() + 1):
            self.workers.addItem(str(value))
        self.set_tooltips()

    def set_tooltips(self) -> None:
        """Method sets tooltips for non-specific line edits"""
        self.set_tooltip(self.included_tables)
        self.set_tooltip(self.excluded_tables)
        self.set_tooltip(self.excluded_columns)
        self.workers.setToolTip(tr("Number of tables compared in parallel"))

    def retranslate(self) -> None:
        """Re-applies the localized static workers tooltip after a language
        switch (#142); the remaining tooltips mirror widget text and are
        re-set programmatically wherever that text changes"""
        self.workers.setToolTip(tr("Number of tables compared in parallel"))

    @staticmethod
    def set_tooltip(element: QLineEdit) -> None:
        """Unified method for setting tooltip"""
        element.setToolTip(element.text().replace(",", ",\n"))


class SqlLineEdits:
    """Intended for specific line edits, related to SQL variables"""

    def __init__(self):
        self.host: QLineEdit = QLineEdit()
        self.port: QLineEdit = QLineEdit()
        self.user: QLineEdit = QLineEdit()
        self.password: QLineEdit = QLineEdit()
        self.base: ClickableLineEdit = ClickableLineEdit()
        self.engine: QComboBox = QComboBox()
        self.engine.addItems(["mysql", "postgres", "sqlite"])
        self.prepare_line_edits()
        self.set_tooltip()

    def set_tooltip(self) -> None:
        """Method sets tooltips to instance of class sql-related line edits"""
        self.host.setToolTip(self.host.text())
        self.port.setToolTip(self.port.text())
        self.user.setToolTip(self.user.text())
        self.base.setToolTip(self.base.text())

    def prepare_line_edits(self) -> None:
        """Method intended for default hiding database line_edit
        and setting echo mode to password line_edit"""
        self.password.setEchoMode(QLineEdit.Password)
        self.base.hide()
