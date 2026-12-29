"""Module intended to store progress window class"""

import logging
from types import SimpleNamespace

from PyQt5.QtCore import QThread, pyqtSignal
from PyQt5.QtWidgets import QDialog, QGridLayout, QLabel, QProgressBar, QPushButton
from configuration.sql_variables import SqlVariables
from configuration.localization import tr
from configuration.variables import Variables
from helpers.guards import LoggedSuppress
from logic.start_comparing import start, write_summary


class ComparingThread(QThread):
    """Thread intended to run comparing task out of the UI thread"""

    def __init__(self, variables: Variables, progress_window):
        super().__init__()
        self.variables = variables
        self.progress_window = progress_window

    def run(self) -> None:
        """Method performs comparing in separate thread"""
        # A leftover cancel flag from a previous run must not skip the new one.
        cancel_event = getattr(self.variables, "cancel_event", None)
        if cancel_event is not None:
            cancel_event.clear()
        guard = LoggedSuppress(
            self.variables.sql_variables.logger, "Comparing failed in UI thread", Exception
        )
        summary = None
        with guard:
            summary = start(self.variables, self.progress_window)
        if guard.failed():
            self.progress_window.set_result_label("Comparing failed, see logs...", False)
            return
        if summary is not None:
            write_summary(self.variables, summary)


class ProgressWindow(QDialog):
    """Class contained implementation of progress window"""

    title_changed = pyqtSignal(str)
    schema_progress_changed = pyqtSignal(int)
    data_progress_changed = pyqtSignal(int)
    schema_label_changed = pyqtSignal(str)
    data_label_changed = pyqtSignal(str)
    result_label_changed = pyqtSignal(str)
    result_label_linkified = pyqtSignal(bool)
    inventory_label_changed = pyqtSignal(str)
    inventory_label_linkified = pyqtSignal(bool)
    index_label_changed = pyqtSignal(str)
    index_label_linkified = pyqtSignal(bool)

    def __init__(self, variables: Variables, check_schema: bool):
        super().__init__()
        self.setGeometry(50, 50, 500, 300)
        grid: QGridLayout = QGridLayout()
        grid.setSpacing(5)
        self.setLayout(grid)
        self.sql_variables: SqlVariables = variables.sql_variables
        self.variables: Variables = variables
        # The seven progress widgets live in one bundle, so the window object
        # keeps a small surface; the setters address them via signals only.
        self.widgets = SimpleNamespace(
            progress_schema=QProgressBar(self),
            progress_data=QProgressBar(self),
            schema_label=QLabel(),
            data_label=QLabel(),
            result_label=QLabel(),
            inventory_label=QLabel(),
            index_label=QLabel(),
        )
        self.btn_ok: QPushButton = QPushButton("OK")
        self.btn_ok.setEnabled(False)
        if isinstance(self.btn_ok, QPushButton):
            self.btn_ok.clicked.connect(self.ok_pressed)
        self.logger: logging.Logger = variables.sql_variables.logger
        schema_checking: QLabel = QLabel(tr("Schema checking"))
        data_checking: QLabel = QLabel(tr("Data checking"))
        grid.addWidget(schema_checking, 0, 0, 1, 1)
        grid.addWidget(self.widgets.progress_schema, 0, 1, 1, 1)
        grid.addWidget(self.widgets.schema_label, 1, 0, 1, 2)
        grid.addWidget(data_checking, 2, 0, 1, 1)
        grid.addWidget(self.widgets.progress_data, 2, 1, 1, 1)
        grid.addWidget(self.widgets.data_label, 3, 0, 1, 2)
        grid.addWidget(self.widgets.result_label, 4, 0, 1, 2)
        grid.addWidget(self.widgets.inventory_label, 5, 0, 1, 2)
        grid.addWidget(self.widgets.index_label, 6, 0, 1, 2)
        grid.addWidget(self.btn_ok, 7, 1, 1, 2)
        self.visible_schema_progress_bar(check_schema, schema_checking)
        self.connect_signals()
        self.comparing_thread = ComparingThread(variables, self)
        self.comparing_thread.finished.connect(self.finish_comparing)
        self.show()
        self.comparing_thread.start()

    def connect_signals(self) -> None:
        """Connects thread-safe signals to widget slots"""
        self.title_changed.connect(self.setWindowTitle)
        self.schema_progress_changed.connect(self.widgets.progress_schema.setValue)
        self.data_progress_changed.connect(self.widgets.progress_data.setValue)
        self.schema_label_changed.connect(self.widgets.schema_label.setText)
        self.data_label_changed.connect(self.widgets.data_label.setText)
        self.result_label_changed.connect(self.widgets.result_label.setText)
        self.result_label_linkified.connect(self.widgets.result_label.setOpenExternalLinks)
        self.inventory_label_changed.connect(self.widgets.inventory_label.setText)
        self.inventory_label_linkified.connect(self.widgets.inventory_label.setOpenExternalLinks)
        self.index_label_changed.connect(self.widgets.index_label.setText)
        self.index_label_linkified.connect(self.widgets.index_label.setOpenExternalLinks)

    def visible_schema_progress_bar(self, check_schema, schema_checking) -> None:
        """Make visible schema label and progress bar"""
        if not check_schema:
            schema_checking.setVisible(False)
            self.widgets.progress_schema.setVisible(False)
            self.widgets.schema_label.setVisible(False)

    def finish_comparing(self) -> None:
        """Slot enables OK button after comparing thread is finished"""
        self.btn_ok.setEnabled(True)

    def set_comparing_title(self, title: str) -> None:
        """Thread-safe window title update from comparing thread"""
        self.title_changed.emit(tr(title))

    def set_schema_progress(self, completed: int) -> None:
        """Thread-safe schema progress bar update from comparing thread"""
        self.schema_progress_changed.emit(completed)

    def set_schema_label(self, message: str) -> None:
        """Thread-safe schema label update from comparing thread"""
        self.schema_label_changed.emit(tr(message))

    def set_data_progress(self, completed: int) -> None:
        """Thread-safe data progress bar update from comparing thread"""
        self.data_progress_changed.emit(completed)

    def set_data_label(self, message: str) -> None:
        """Thread-safe data label update from comparing thread"""
        self.data_label_changed.emit(tr(message))

    def set_result_label(self, message: str, link: bool) -> None:
        """Thread-safe result label update from comparing thread"""
        self.result_label_linkified.emit(link)
        self.result_label_changed.emit(tr(message))

    def set_inventory_label(self, message: str, link: bool) -> None:
        """Thread-safe inventory label update from comparing thread"""
        self.inventory_label_linkified.emit(link)
        self.inventory_label_changed.emit(tr(message))

    def set_index_label(self, message: str, link: bool) -> None:
        """Thread-safe summary page label update from comparing thread"""
        self.index_label_linkified.emit(link)
        self.index_label_changed.emit(tr(message))

    def ok_pressed(self):
        """Method closes progress window by pressing button"""
        self.close()

    def done(self, result) -> None:
        """Cancels the comparison when the window is closed while running.

        Overrides QDialog.done, so every close path is covered: the OK
        button, the window-manager close box and the Esc key (the plain
        closeEvent override used to miss the Esc path). The cancel flag
        is checked between tables and between result batches, so the run
        stops at the next safe point; the window hides and the partial
        summary is still written (issue #107)."""
        if self.comparing_thread.isRunning():
            self.variables.cancel_event.set()
            self.logger.warning("Progress window closed while comparing, cancellation requested")
        super().done(result)
