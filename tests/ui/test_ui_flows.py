"""Scenario tests of configuration flows on real widgets (U2/U6/U7/U9/U11 guards)"""

import logging
from types import SimpleNamespace

import pytest
from PyQt5.QtWidgets import QComboBox

import main_file
from configuration.default_variables import DefaultValues
from configuration.variables import Variables
from custom_ui_elements.advanced_settings import AdvancedSettingsItem
from qt_support import SKIP_REASON, qapplication_supported
from ui_test_helpers import make_main_window, patch_warning_recorder, set_results_dir

pytestmark = [
    pytest.mark.ui,
    pytest.mark.skipif(not qapplication_supported(), reason=SKIP_REASON),
    pytest.mark.usefixtures("qapp"),
]


def make_stub_line_edits_logic(selection):
    """Returns a LineEditsLogic stub whose set_db always returns the selection"""

    class StubLineEditsLogic:  # pylint: disable=too-few-public-methods
        """Stub for LineEditsLogic with a canned selection"""

        def __init__(self, _variables):
            pass

        def set_db(self, _databases, _base):
            """Returns the canned selection"""
            return selection

    return StubLineEditsLogic


def test_set_default_restores_fresh_defaults(qtbot, tmp_path, monkeypatch):
    """Reset refreshes widget values from fresh defaults, not from stores (U6)"""
    set_results_dir(monkeypatch, tmp_path)
    variables = Variables()
    configuration = SimpleNamespace(variables=variables, logger=variables.system_config.logger)
    dialog = AdvancedSettingsItem(configuration)
    qtbot.addWidget(dialog)
    dialog.main_ui.line_edits.retry_attempts.setText("999")
    dialog.advanced_logic.set_default()
    fresh = DefaultValues()
    expected = str(fresh.constants.get("retry_attempts"))
    assert dialog.main_ui.line_edits.retry_attempts.text() == expected
    assert dialog.main_ui.line_edits.path_to_logs.text() == str(
        variables.system_config.path_to_logs
    )


def test_combo_boxes_value_stores_int_level(qtbot):
    """Logging level combo stores an int level into system config (U7)"""
    combo = QComboBox()
    qtbot.addWidget(combo)
    combo.addItems(["INFO", "DEBUG"])
    combo.setCurrentIndex(1)
    fields = SimpleNamespace(logging_level=logging.INFO)
    logger = logging.getLogger("ui_flows_level")
    logger.setLevel(logging.INFO)
    AdvancedSettingsItem.set_combo_boxes_value(
        combo, fields, "logging_level", logger  # type: ignore[arg-type]
    )
    assert fields.logging_level == logging.DEBUG
    assert logger.level == logging.DEBUG


def test_combo_boxes_value_ignores_unknown_level(qtbot):
    """Non-level combo text leaves config and logger untouched (U7)"""
    combo = QComboBox()
    qtbot.addWidget(combo)
    combo.addItems(["INFO", "BOGUS"])
    combo.setCurrentIndex(1)
    fields = SimpleNamespace(logging_level=logging.INFO)
    logger = logging.getLogger("ui_flows_bogus")
    logger.setLevel(logging.INFO)
    AdvancedSettingsItem.set_combo_boxes_value(
        combo, fields, "logging_level", logger  # type: ignore[arg-type]
    )
    assert fields.logging_level == logging.INFO
    assert logger.level == logging.INFO


def test_open_file_invalid_json_warns(qtbot, monkeypatch, tmp_path):
    """Broken config file shows a warning instead of crashing (U2)"""
    main_window = make_main_window(qtbot, tmp_path, monkeypatch)
    bad_file = tmp_path / "bad.json"
    bad_file.write_text("{not json", encoding="utf-8")
    warnings_box = patch_warning_recorder(monkeypatch, "main_file.QMessageBox.warning")
    monkeypatch.setattr(
        main_file.QFileDialog, "getOpenFileName", lambda *args, **kwargs: (str(bad_file), "")
    )
    main_window.open_file()
    assert len(warnings_box) == 1
    assert "invalid format" in warnings_box[0][2]


def test_open_file_cancel_is_silent(qtbot, monkeypatch, tmp_path):
    """Cancelling the open dialog produces no warnings (U2)"""
    main_window = make_main_window(qtbot, tmp_path, monkeypatch)
    warnings_box = patch_warning_recorder(monkeypatch, "main_file.QMessageBox.warning")
    monkeypatch.setattr(main_file.QFileDialog, "getOpenFileName", lambda *args, **kwargs: ("", ""))
    main_window.open_file()
    assert not warnings_box


def test_open_file_unknown_keys_warn(qtbot, monkeypatch, tmp_path):
    """A config with typo'd top-level keys loads but warns visibly (#133)"""
    main_window = make_main_window(qtbot, tmp_path, monkeypatch)
    config_file = tmp_path / "cfg.json"
    config_file.write_text('{"check_schema": true, "comparing_stepp": 5}', encoding="utf-8")
    warnings_box = patch_warning_recorder(monkeypatch, "main_file.QMessageBox.warning")
    monkeypatch.setattr(
        main_file.QFileDialog,
        "getOpenFileName",
        lambda *args, **kwargs: (str(config_file), ""),
    )
    monkeypatch.setattr(main_window.logic, "check_host", lambda *args, **kwargs: None)
    main_window.open_file()
    assert len(warnings_box) == 1
    assert "comparing_stepp" in warnings_box[0][2]
    assert "check_schema" not in warnings_box[0][2]
    # the config still applies despite the unknown key
    checks = main_window.main_window.variables.default_values.checks_customization
    assert checks.get("check_schema") is True


def test_write_to_file_os_error_warns(qtbot, monkeypatch, tmp_path):
    """Unwritable save target shows a warning and keeps the app alive (U11)"""
    main_window = make_main_window(qtbot, tmp_path, monkeypatch)
    warnings_box = patch_warning_recorder(monkeypatch, "main_file.QMessageBox.warning")

    def boom(*args, **kwargs):
        """Always fails like a full disk"""
        raise OSError("disk full")

    monkeypatch.setattr(
        main_file.QFileDialog,
        "getSaveFileName",
        lambda *args, **kwargs: (str(tmp_path / "cfg.json"), ""),
    )
    monkeypatch.setattr(main_file.json, "dump", boom)
    main_window.write_to_file({"a": 1}, main_window.main_window.variables.logger)
    assert len(warnings_box) == 1
    assert "could not be saved" in warnings_box[0][2]


def test_set_db_cancelled_does_not_reconnect(qtbot, monkeypatch, tmp_path):
    """Cancelled database selection does not re-warm the connection (U9)"""
    main_window = make_main_window(qtbot, tmp_path, monkeypatch)
    warmed = []
    prod = main_window.main_window.variables.sql_variables.prod
    monkeypatch.setattr(prod, "warming_up", lambda: warmed.append(True))
    monkeypatch.setattr("ui_logic.buttons.LineEditsLogic", make_stub_line_edits_logic(None))
    main_window.logic.set_db("prod")
    assert not warmed


def test_set_db_success_warms_connection_once(qtbot, monkeypatch, tmp_path):
    """Successful database selection warms the connection exactly once (U9)"""
    main_window = make_main_window(qtbot, tmp_path, monkeypatch)
    warmed = []
    prod = main_window.main_window.variables.sql_variables.prod
    monkeypatch.setattr(prod, "warming_up", lambda: warmed.append(True))
    monkeypatch.setattr("ui_logic.buttons.LineEditsLogic", make_stub_line_edits_logic("db2"))
    main_window.logic.set_db("prod")
    assert warmed == [True]
    line_edits = main_window.logic.main_ui.line_edits.__dict__.get("prod")
    assert line_edits is not None
    assert line_edits.base.text() == "db2"
