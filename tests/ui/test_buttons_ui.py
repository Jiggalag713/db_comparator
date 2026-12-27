"""Tests of ButtonsLogic flows on the real main window (widgets real, IO faked)"""

import logging
import sqlite3

import pytest
from PyQt5.QtWidgets import QDialog
from sqlalchemy import create_engine

import ui_logic.buttons
from qt_support import SKIP_REASON, qapplication_supported
from ui_logic.buttons import ButtonsLogic
from ui_test_helpers import make_main_window, patch_warning_recorder, status_bar

pytestmark = [
    pytest.mark.ui,
    pytest.mark.skipif(not qapplication_supported(), reason=SKIP_REASON),
    pytest.mark.usefixtures("qapp"),
]


def test_clear_all_resets_inputs_and_status(qtbot, tmp_path, monkeypatch):
    """Clear all empties line edits, resets widgets and reports disconnection"""
    window = make_main_window(qtbot, tmp_path, monkeypatch)
    ui_elements = window.logic.main_ui
    ui_elements.line_edits.prod.host.setText("h1")
    ui_elements.line_edits.test.base.setText("db1")
    ui_elements.line_edits.excluded_tables.setText("t1,t2")
    ui_elements.line_edits.prod.engine.setCurrentText("postgres")

    window.logic.clear_all()

    assert ui_elements.line_edits.prod.host.text() == ""
    assert ui_elements.line_edits.test.base.text() == ""
    assert ui_elements.line_edits.excluded_tables.text() == ""
    assert ui_elements.line_edits.prod.engine.currentText() == "mysql"
    assert not ui_elements.buttons.btn_set_configuration.isEnabled()
    assert status_bar(window).currentMessage() == "Prod disconnected, test disconnected"
    assert not ui_elements.line_edits.prod.base.isVisible()


def test_set_sql_credentials_reads_line_edits(qtbot, tmp_path, monkeypatch):
    """Credentials are copied from prod line edits into sql variables"""
    window = make_main_window(qtbot, tmp_path, monkeypatch)
    ui_elements = window.logic.main_ui
    ui_elements.line_edits.prod.host.setText("127.0.0.1")
    ui_elements.line_edits.prod.port.setText("3306")
    ui_elements.line_edits.prod.user.setText("user1")
    ui_elements.line_edits.prod.password.setText("pass1")
    ui_elements.line_edits.prod.base.setText("base1")

    prod = window.logic.variables.sql_variables.prod
    ButtonsLogic.set_sql_credentials(prod, ui_elements.line_edits.prod)

    assert prod.credentials.host == "127.0.0.1"
    assert prod.credentials.port == "3306"
    assert prod.credentials.user == "user1"
    assert prod.credentials.password == "pass1"
    assert prod.credentials.base == "base1"


def test_check_host_without_engine_reports_disconnection(qtbot, tmp_path, monkeypatch):
    """Missing engine is reported as an error without status change"""
    window = make_main_window(qtbot, tmp_path, monkeypatch)
    calls = patch_warning_recorder(monkeypatch, "ui_logic.buttons.QMessageBox.warning")
    status_bar(window).clearMessage()

    window.logic.check_prod_host()

    assert not calls
    assert status_bar(window).currentMessage() == ""


def test_check_host_connection_failure_warns_and_updates_status(qtbot, tmp_path, monkeypatch):
    """Failed warm-up warns the user and shows disconnected state"""
    window = make_main_window(qtbot, tmp_path, monkeypatch)
    calls = patch_warning_recorder(monkeypatch, "ui_logic.buttons.QMessageBox.warning")
    line_edits = window.logic.main_ui.line_edits.prod
    line_edits.host.setText("127.0.0.1")
    line_edits.base.setText("base1")
    prod = window.logic.variables.sql_variables.prod

    def failing_warm_up():
        """Imitates connection failure"""
        raise RuntimeError("boom")

    monkeypatch.setattr(prod, "warming_up", failing_warm_up)
    status_bar(window).clearMessage()
    window.logic.check_prod_host()

    assert len(calls) == 1
    assert status_bar(window).currentMessage() == "127.0.0.1:base1 disconnected"


def test_check_host_with_engine_reports_connection(qtbot, tmp_path, monkeypatch):
    """Working engine is reported as connected state"""
    window = make_main_window(qtbot, tmp_path, monkeypatch)
    calls = patch_warning_recorder(monkeypatch, "ui_logic.buttons.QMessageBox.warning")
    line_edits = window.logic.main_ui.line_edits.prod
    line_edits.host.setText("127.0.0.1")
    line_edits.base.setText("base1")
    prod = window.logic.variables.sql_variables.prod

    def fake_warm_up():
        """Provides a ready engine without network"""
        prod.engine = create_engine("sqlite://")

    monkeypatch.setattr(prod, "warming_up", fake_warm_up)
    status_bar(window).clearMessage()
    window.logic.check_prod_host()

    assert not calls
    assert status_bar(window).currentMessage() == "127.0.0.1:base1 connected"
    if prod.engine is not None:
        prod.engine.dispose()


def test_check_host_sqlite_file_connects(qtbot, tmp_path, monkeypatch):
    """sqlite engine connects offline against a real file database (#110)"""
    window = make_main_window(qtbot, tmp_path, monkeypatch)
    calls = patch_warning_recorder(monkeypatch, "ui_logic.buttons.QMessageBox.warning")
    db_path = str(tmp_path / "prod.db")
    connection = sqlite3.connect(db_path)
    connection.execute("create table stuff (id integer)")
    connection.commit()
    connection.close()
    line_edits = window.logic.main_ui.line_edits.prod
    line_edits.engine.setCurrentText("sqlite")
    line_edits.base.setText(db_path)
    prod = window.logic.variables.sql_variables.prod

    status_bar(window).clearMessage()
    window.logic.check_prod_host()

    assert not calls
    assert prod.engine is not None
    assert prod.credentials.engine == "sqlite"
    assert status_bar(window).currentMessage().endswith("connected")
    if prod.engine is not None:
        prod.engine.dispose()


def test_start_work_without_tables_skips_progress(qtbot, tmp_path, monkeypatch):
    """Empty reflection on either side prevents progress window from opening"""
    window = make_main_window(qtbot, tmp_path, monkeypatch)
    created = []

    class FakeProgress:  # pylint: disable=too-few-public-methods
        """ProgressWindow stub"""

        def __init__(self, variables, schema_checking):
            created.append((variables, schema_checking))

        def exec(self):
            """No-op: window auto-closed"""

    monkeypatch.setattr(ui_logic.buttons, "ProgressWindow", FakeProgress)
    window.logic.start_work(True)

    assert not created


def test_start_work_with_tables_runs_progress(qtbot, tmp_path, monkeypatch):
    """Both sides reflected — progress window opens in the requested mode"""
    window = make_main_window(qtbot, tmp_path, monkeypatch)
    created = []
    window.logic.variables.sql_variables.prod.tables = {"t1": ["c1"]}
    window.logic.variables.sql_variables.test.tables = {"t1": ["c1"]}

    class FakeProgress:  # pylint: disable=too-few-public-methods
        """ProgressWindow stub"""

        def __init__(self, variables, schema_checking):
            created.append((variables, schema_checking))

        def exec(self):
            """No-op: window auto-closed"""

    monkeypatch.setattr(ui_logic.buttons, "ProgressWindow", FakeProgress)
    window.logic.start_work(True)

    assert created == [(window.logic.variables, True)]


def test_set_db_cancelled_keeps_base_empty(qtbot, tmp_path, monkeypatch):
    """Cancelled selection logs and leaves the base line edit unchanged"""
    window = make_main_window(qtbot, tmp_path, monkeypatch)

    class FakeLineEditsLogic:  # pylint: disable=too-few-public-methods
        """LineEditsLogic stub with cancelled selection"""

        def __init__(self, _variables):
            pass

        def set_db(self, _databases, _base):
            """Imitates cancelled dialog"""
            return ""

    monkeypatch.setattr(ui_logic.buttons, "LineEditsLogic", FakeLineEditsLogic)
    prod = window.logic.variables.sql_variables.prod
    monkeypatch.setattr(prod, "warming_up", lambda: None)

    window.logic.set_db("prod")

    assert window.logic.main_ui.line_edits.prod.base.text() == ""


def test_set_db_updates_base_and_status(qtbot, tmp_path, monkeypatch):
    """Selected database is written to the line edit and reported in the bar"""
    window = make_main_window(qtbot, tmp_path, monkeypatch)

    class FakeLineEditsLogic:  # pylint: disable=too-few-public-methods
        """LineEditsLogic stub with canned selection"""

        def __init__(self, _variables):
            pass

        def set_db(self, _databases, _base):
            """Returns the canned selection"""
            return "chosen"

    monkeypatch.setattr(ui_logic.buttons, "LineEditsLogic", FakeLineEditsLogic)
    prod = window.logic.variables.sql_variables.prod
    prod.credentials.host = "127.0.0.1"

    def fake_warm_up():
        """Provides a ready engine without network"""
        prod.engine = create_engine("sqlite://")

    monkeypatch.setattr(prod, "warming_up", fake_warm_up)
    status_bar(window).clearMessage()
    window.logic.set_db("prod")

    assert window.logic.main_ui.line_edits.prod.base.text() == "chosen"
    assert status_bar(window).currentMessage() == "127.0.0.1:chosen connected"
    if prod.engine is not None:
        prod.engine.dispose()


def test_set_db_incompatible_instance_is_rejected(qtbot, tmp_path, monkeypatch):
    """Unknown instance type is logged critically and ignored"""
    window = make_main_window(qtbot, tmp_path, monkeypatch)
    before = status_bar(window).currentMessage()
    window.logic.set_db("unknown")
    assert status_bar(window).currentMessage() == before


def test_advanced_accepted_keeps_dialog_level(qtbot, tmp_path, monkeypatch):
    """Accepted dialog keeps the level set inside it and applies it to logger"""
    window = make_main_window(qtbot, tmp_path, monkeypatch)
    dialog = window.logic.advanced_settings
    variables = window.logic.variables
    logger = variables.system_config.logger
    initial_level = logger.level
    variables.system_config.logging_level = logging.INFO

    def fake_exec():
        """Imitates accepted dialog without event loop"""
        variables.system_config.logging_level = logging.DEBUG
        dialog.setResult(QDialog.Accepted)

    monkeypatch.setattr(dialog, "exec_", fake_exec)
    try:
        window.logic.advanced()

        assert variables.system_config.logging_level == logging.DEBUG
        assert logger.level == logging.DEBUG
    finally:
        logger.setLevel(initial_level)


def test_advanced_rejected_restores_previous_level(qtbot, tmp_path, monkeypatch):
    """Rejected dialog restores the logging level and logger state"""
    window = make_main_window(qtbot, tmp_path, monkeypatch)
    dialog = window.logic.advanced_settings
    variables = window.logic.variables
    logger = variables.system_config.logger
    initial_level = logger.level
    variables.system_config.logging_level = logging.INFO

    def fake_exec():
        """Imitates rejected dialog touching the level"""
        variables.system_config.logging_level = logging.DEBUG
        dialog.setResult(QDialog.Rejected)

    monkeypatch.setattr(dialog, "exec_", fake_exec)
    try:
        window.logic.advanced()

        assert variables.system_config.logging_level == logging.INFO
        assert logger.level == logging.INFO
    finally:
        logger.setLevel(initial_level)
