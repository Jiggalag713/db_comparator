#!/usr/bin/python3
# -*- coding: utf-8 -*-
"""Main class of application"""

import json
import os
import sys
from os import _exit as hard_exit  # os._exit: skips interpreter finalization (see __main__)
from types import SimpleNamespace
from typing import Any

import PyQt5
from PyQt5.QtGui import QIcon
from PyQt5.QtWidgets import QApplication, QWidget, QMainWindow, QAction, qApp, QCheckBox
from PyQt5.QtWidgets import QMenu, QStatusBar, QFileDialog, QMessageBox

from configuration.main_config import Configuration
from configuration import localization
from configuration.localization import tr
from configuration.variables import Variables
from custom_ui_elements.advanced_settings import AdvancedSettingsItem
from ui_logic.buttons import ButtonsLogic
from ui_logic import config_serialization
from ui_logic.line_edits import LineEditsLogic
from ui_logic.recent_configs import RecentConfigs
from ui_logic.table_calculation import TableCalculation

ICON_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "resources", "slowpoke.png")


def _ensure_qt_plugin_path() -> None:
    """Points Qt at the PyQt5 wheel platform plugins.

    Qt 5.15 resolves its plugins directory through the ANSI code page, so a
    non-ASCII user home (e.g. Cyrillic 'Администратор') becomes literal '?'
    and plugin lookup fails with a fatal 'no Qt platform plugin could be
    initialized' dialog. The environment variable is UTF-16 on Windows and
    immune to that conversion."""
    plugins_dir = os.path.join(os.path.dirname(PyQt5.__file__), "Qt5", "plugins", "platforms")
    if os.path.isdir(plugins_dir):
        os.environ.setdefault("QT_QPA_PLATFORM_PLUGIN_PATH", plugins_dir)


_ensure_qt_plugin_path()


class MainUI(QWidget):
    """Class, contained almost all application UI elements"""

    def __init__(self, status_bar):
        super().__init__()
        self.status_bar: QStatusBar = status_bar
        self.variables = Variables()
        self.configuration = Configuration(self.variables)
        self.setLayout(self.configuration.ui_elements.positions.grid)
        checkboxes = self.configuration.ui_elements.checkboxes
        radio_buttons = self.configuration.ui_elements.radio_buttons
        self.configuration.variables.default_values.set_default_values(checkboxes, radio_buttons)
        self.advanced_settings = AdvancedSettingsItem(self.configuration)
        self.setWindowTitle("db_comparator")
        self.setWindowIcon(QIcon(ICON_PATH))

    def retranslate(self) -> None:
        """Re-translates the main window UI elements after a language switch"""
        ui = self.configuration.ui_elements
        ui.labels.retranslate()
        ui.buttons.retranslate()
        ui.line_edits.retranslate()
        ui.retranslate()
        # The advanced settings window is a singleton created at startup,
        # so it needs an explicit retranslation too (issue #142 review).
        self.advanced_settings.setWindowTitle(tr("Advanced settings"))
        self.advanced_settings.main_ui.retranslate()


class MainWindow(QMainWindow):
    """MainWindow class contains all UI elements"""

    def __init__(self):
        super().__init__()

        self.status_bar = self.statusBar()
        if self.status_bar:
            self.status_bar.showMessage("Prod disconnected, test disconnected")
        self.main_window = MainUI(self.status_bar)
        self.setCentralWidget(self.main_window)
        self.menu_bar = self.menuBar()
        table_calculation = TableCalculation(self.main_window.configuration.variables)
        self.logic = ButtonsLogic(self.main_window, table_calculation)
        self.line_edits_logic = LineEditsLogic(self.main_window.configuration.variables)
        self.recent_configs = RecentConfigs()
        # The File menu and its actions/submenus are only used together, so
        # they share one bundle attribute (issue #148).
        self.menus = SimpleNamespace(
            menu=None,
            recent_menu=None,
            open_action=None,
            compare_action=None,
            save_action=None,
            exit_action=None,
            language_menu=None,
            lang_en_action=None,
            lang_ru_action=None,
        )
        self.menus.menu = self.get_menu()
        self.add_connects(table_calculation)

        self.setGeometry(300, 300, 900, 600)
        self.setWindowTitle("db_comparator")
        self.setWindowIcon(QIcon(ICON_PATH))
        self.show()

    def add_connects(self, table_calculation):
        """Method intended for set connections between UI elements and methods"""
        buttons = self.main_window.configuration.ui_elements.buttons
        buttons.btn_advanced.clicked.connect(self.logic.advanced)
        buttons.btn_clear_all.clicked.connect(self.logic.clear_all)
        checkboxes = self.main_window.configuration.ui_elements.checkboxes
        buttons.btn_set_configuration.clicked.connect(
            lambda: self.logic.start_work(self.get_state(checkboxes.get("check_schema")))
        )
        buttons.btn_check_prod.clicked.connect(self.logic.check_prod_host)
        buttons.btn_check_test.clicked.connect(self.logic.check_test_host)

        line_edits = self.main_window.configuration.ui_elements.line_edits
        line_edits.excluded_tables.clicked.connect(
            lambda: self.set_excluded_tables(table_calculation)
        )
        line_edits.excluded_columns.clicked.connect(self.set_excluded_columns)
        line_edits.included_tables.clicked.connect(
            lambda: self.set_included_tables(table_calculation)
        )
        line_edits.prod.base.clicked.connect(lambda: self.logic.set_db("prod"))
        line_edits.test.base.clicked.connect(lambda: self.logic.set_db("test"))

    def get_menu(self) -> QMenu | Any | None:
        """Method builds main window menu"""
        open_action: QAction = QAction(QIcon("open.png"), tr("&Open"), self.main_window)
        open_action.setShortcut("Ctrl+O")
        open_action.setStatusTip(tr("Open custom file with cmp_properties"))
        open_action.triggered.connect(self.load_properties)

        compare_action: QAction = QAction(QIcon("compare.png"), tr("&Compare"), self.main_window)
        compare_action.setShortcut("Ctrl+F")
        compare_action.setStatusTip(tr("Run comparing"))
        checkboxes = self.main_window.configuration.ui_elements.checkboxes
        compare_action.triggered.connect(
            lambda: self.logic.start_work(self.get_state(checkboxes.get("check_schema")))
        )

        save_action: QAction = QAction(QIcon("save.png"), tr("&Save"), self.main_window)
        save_action.setShortcut("Ctrl+S")
        save_action.setStatusTip(tr("Save current configuration to file"))
        save_action.triggered.connect(self.save_properties)

        exit_action = QAction(QIcon("exit.png"), tr("&Exit"), self.main_window)
        exit_action.setShortcut("Ctrl+Q")
        exit_action.setStatusTip(tr("Exit application"))
        exit_action.triggered.connect(qApp.quit)

        if self.menu_bar:
            file_menu = self.menu_bar.addMenu(tr("&File"))
            if file_menu:
                file_menu.addAction(open_action)
                self.menus.recent_menu = file_menu.addMenu(tr("&Open Recent"))
                self.rebuild_recent_menu()
                file_menu.addAction(save_action)
                file_menu.addAction(compare_action)
                self.add_language_menu(file_menu)
                file_menu.addAction(exit_action)
            self.menus.open_action = open_action
            self.menus.compare_action = compare_action
            self.menus.save_action = save_action
            self.menus.exit_action = exit_action
            return file_menu
        return None

    def add_language_menu(self, file_menu: QMenu) -> None:
        """Adds the File → Language submenu; language names stay native (#142)"""
        self.menus.language_menu = file_menu.addMenu(tr("&Language"))
        if self.menus.language_menu:
            en_action = QAction("English", self.main_window)
            en_action.setCheckable(True)
            en_action.triggered.connect(lambda: self.apply_language("en"))
            ru_action = QAction("Русский", self.main_window)
            ru_action.setCheckable(True)
            ru_action.triggered.connect(lambda: self.apply_language("ru"))
            self.menus.language_menu.addAction(en_action)
            self.menus.language_menu.addAction(ru_action)
            self.menus.lang_en_action = en_action
            self.menus.lang_ru_action = ru_action
            self.sync_language_actions()

    def sync_language_actions(self) -> None:
        """Keeps the Language menu checkmarks in sync with the active language"""
        current = localization.current_language()
        if self.menus.lang_en_action is not None:
            self.menus.lang_en_action.setChecked(current == "en")
        if self.menus.lang_ru_action is not None:
            self.menus.lang_ru_action.setChecked(current == "ru")

    def apply_language(self, lang: str) -> None:
        """Switches the UI language from the menu or a loaded configuration
        and stores the choice in default_values (issue #142)"""
        if localization.current_language() != lang:
            localization.set_language(lang)
            self.main_window.variables.default_values.language = lang
            self.main_window.retranslate()
            self.retranslate_ui()
        self.sync_language_actions()

    def retranslate_ui(self) -> None:
        """Re-sets menu texts after a language switch (issue #142)"""
        if self.menus.open_action is not None:
            self.menus.open_action.setText(tr("&Open"))
            self.menus.open_action.setStatusTip(tr("Open custom file with cmp_properties"))
        if self.menus.compare_action is not None:
            self.menus.compare_action.setText(tr("&Compare"))
            self.menus.compare_action.setStatusTip(tr("Run comparing"))
        if self.menus.save_action is not None:
            self.menus.save_action.setText(tr("&Save"))
            self.menus.save_action.setStatusTip(tr("Save current configuration to file"))
        if self.menus.exit_action is not None:
            self.menus.exit_action.setText(tr("&Exit"))
            self.menus.exit_action.setStatusTip(tr("Exit application"))
        if self.menus.menu is not None:
            self.menus.menu.setTitle(tr("&File"))
        if self.menus.recent_menu is not None:
            self.menus.recent_menu.setTitle(tr("&Open Recent"))
        if self.menus.language_menu is not None:
            self.menus.language_menu.setTitle(tr("&Language"))
        self.rebuild_recent_menu()
        self.sync_language_actions()

    @staticmethod
    def get_state(checkbox: Any | None) -> bool:
        """Returns current state of checkbox"""
        if isinstance(checkbox, QCheckBox):
            return checkbox.isChecked()
        return True

    def save_properties(self):
        """Runs process for saving property"""
        variables = self.main_window.configuration.variables
        config = config_serialization.save_configuration(variables)
        self.write_to_file(config, variables.logger)

    def write_to_file(self, data, logger) -> None:
        """Writes properties, converted to JSON, to file"""
        file_name, _ = QFileDialog.getSaveFileName(
            self, "QFileDialog.getSaveFileName()", "", "All Files (*);;Text Files (*.txt)"
        )
        if file_name:
            try:
                with open(file_name, "w", encoding="utf-8") as file:
                    json.dump(data, file, indent=4)
            except OSError as err:
                self.main_window.variables.logger.error(
                    "Configuration file could not be written: %s", err
                )
                QMessageBox.warning(
                    self, "db_comparator", tr("Configuration file could not be saved")
                )
                return
            logger.info(f"Configuration successfully saved to {file_name}")

    def load_properties(self):
        """Runs process for loading properties"""
        file_name = self.open_file()
        if file_name:
            self.apply_config_file()
            self.remember_config(file_name)

    def open_recent(self, file_name: str) -> None:
        """Loads a configuration chosen in the Open Recent menu (issue #109)"""
        if self.open_file_path(file_name):
            self.apply_config_file()
            self.remember_config(file_name)

    def apply_config_file(self) -> None:
        """Refreshes widgets from internal values and checks both connections"""
        self.main_window.configuration.load_from_internal()
        self.apply_language(self.main_window.variables.default_values.language)
        common = self.logic
        common.check_host(True, self.main_window.variables.sql_variables.prod)
        common.check_host(False, self.main_window.variables.sql_variables.test)

    def remember_config(self, file_name: str) -> None:
        """Puts the file on top of the recent list and refreshes the menu"""
        self.recent_configs.remember(file_name)
        self.rebuild_recent_menu()

    def rebuild_recent_menu(self) -> None:
        """Rebuilds the Open Recent submenu from the stored list (issue #109)"""
        if self.menus.recent_menu is None:
            return
        self.menus.recent_menu.clear()
        paths = self.recent_configs.paths()
        if not paths:
            empty = QAction(tr("&No recent configs"), self.main_window)
            empty.setEnabled(False)
            self.menus.recent_menu.addAction(empty)
            return
        for path in paths:
            action = QAction(path, self.main_window)
            action.triggered.connect(lambda _checked=False, name=path: self.open_recent(name))
            self.menus.recent_menu.addAction(action)

    def open_file(self) -> str:
        """Loads the configuration selected in the dialog; returns its path
        on success, empty string when nothing was loaded"""
        file_name = QFileDialog.getOpenFileName(
            self, tr("Open file"), f"{os.getcwd()}/resources/properties/"
        )[0]
        if self.open_file_path(file_name):
            return file_name
        return ""

    def open_file_path(self, file_name: str) -> bool:
        """Deserializes the configuration file, showing warnings on failure.
        Returns True when the file was read and applied to internal values."""
        try:
            with open(file_name, "r", encoding="utf-8") as file:
                data = file.read()
            unknown = config_serialization.deserialize_config(
                self.main_window.variables, json.loads(data)
            )
            self.main_window.variables.logger.debug(
                "Configuration from file %s " "successfully loaded...", file_name
            )
            if unknown:
                QMessageBox.warning(
                    self,
                    "db_comparator",
                    tr("Unknown configuration keys are ignored") + ": " + ", ".join(unknown),
                )
        except FileNotFoundError as err:
            if file_name:
                self.main_window.variables.logger.error(
                    "Configuration file %s not found: %s",
                    file_name,
                    err.args[1] if err.args else err,
                )
                QMessageBox.warning(self, "db_comparator", tr("Configuration file not found"))
            else:
                self.main_window.variables.logger.warning(
                    "File not found, or, probably, " "you just pressed cancel. Warn: " "%s",
                    err.args[1] if err.args else err,
                )
            return False
        except (json.JSONDecodeError, UnicodeDecodeError) as err:
            self.main_window.variables.logger.error(
                "Configuration file %s has invalid format: %s", file_name, err
            )
            QMessageBox.warning(self, "db_comparator", tr("Configuration file has invalid format"))
            return False
        except OSError as err:
            self.main_window.variables.logger.error(
                "Configuration file %s could not be read: %s", file_name, err
            )
            QMessageBox.warning(self, "db_comparator", tr("Configuration file could not be read"))
            return False
        return True

    def set_excluded_tables(self, table_calculation) -> None:
        """Method sets excluded tables"""
        selected_tables = self.line_edits_logic.get_selected_excluded_tables()
        line_edits = self.main_window.configuration.ui_elements.line_edits
        excluded_tables_line_edit = line_edits.excluded_tables
        tables = self.main_window.configuration.variables.sql_variables.tables
        if not selected_tables:
            tables.excluded = {}
            excluded_tables_line_edit.setText("")
            excluded_tables_line_edit.setToolTip("")
            return
        excluded_tables_line_edit.setText(",".join(selected_tables))
        tables = self.main_window.configuration.variables.sql_variables.tables
        hard_excluded = tables.hard_excluded
        excluded_list = [table for table in selected_tables if table not in hard_excluded]
        tables.excluded = table_calculation.get_tables_dict(excluded_list)
        tooltip_text = excluded_tables_line_edit.text().replace(",", ",\n")
        excluded_tables_line_edit.setToolTip(tooltip_text)
        table_calculation.calculate_excluded_columns()

    def set_included_tables(self, table_calculation) -> None:
        """Method sets included tables to UI"""
        selected_tables = self.line_edits_logic.get_selected_included_tables()
        line_edits = self.main_window.configuration.ui_elements.line_edits
        included_tables_line_edit = line_edits.included_tables
        tables = self.main_window.configuration.variables.sql_variables.tables
        if not selected_tables:
            tables.included = {}
            included_tables_line_edit.setText("")
            included_tables_line_edit.setToolTip("")
            return
        tables.included = table_calculation.get_tables_dict(selected_tables)
        included_tables_line_edit.setText(",".join(selected_tables))
        line_edits.included_tables.setToolTip(",".join(selected_tables))

    def set_excluded_columns(self) -> None:
        """Method sets excluded columns"""
        selected_columns = self.line_edits_logic.get_selected_excluded_columns()
        line_edits = self.main_window.configuration.ui_elements.line_edits
        excluded_columns_line_edit = line_edits.excluded_columns
        columns = self.main_window.configuration.variables.sql_variables.columns
        if not selected_columns:
            columns.excluded = []
            excluded_columns_line_edit.setText("")
            excluded_columns_line_edit.setToolTip("")
            return
        columns.excluded = selected_columns
        excluded_columns_line_edit.setText(",".join(selected_columns))
        line_edits.excluded_columns.setToolTip(",".join(selected_columns))


if __name__ == "__main__":
    app = QApplication(sys.argv)
    try:
        main_window = MainWindow()
    except RuntimeError as err:
        QMessageBox.critical(None, "db_comparator", f"Application failed to start: {err}")
        hard_exit(1)
    exit_code = app.exec_()
    # Qt 5.15.2 teardown access-violates during interpreter finalization
    # (0xC0000005 after the event loop) — hard_exit skips finalization entirely.
    hard_exit(exit_code)
