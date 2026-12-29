"""Tests of the Open Recent menu and engine selector wiring (issue #109)"""

import json

import pytest

from PyQt5.QtCore import QSettings

from main_file import QFileDialog
from qt_support import SKIP_REASON, qapplication_supported
from ui_logic import config_serialization
from ui_logic.recent_configs import MAX_RECENT_CONFIGS, RecentConfigs
from ui_test_helpers import make_main_window, patch_warning_recorder

pytestmark = [
    pytest.mark.ui,
    pytest.mark.skipif(not qapplication_supported(), reason=SKIP_REASON),
    pytest.mark.usefixtures("qapp"),
]


def make_window(qtbot, tmp_path, monkeypatch):
    """Builds the real window with a temp-backed recent list"""
    window = make_main_window(qtbot, tmp_path, monkeypatch)
    ini_format = QSettings.IniFormat  # type: ignore[attr-defined]
    settings = QSettings(str(tmp_path / "recent.ini"), ini_format)
    window.recent_configs = RecentConfigs(settings)
    window.rebuild_recent_menu()
    return window


def write_config(window, tmp_path) -> str:
    """Dumps the current config to a temp file with prod switched to postgres"""
    config = config_serialization.save_configuration(window.main_window.configuration.variables)
    config["prod.engine"] = "postgres"
    config["prod.host"] = "engine-host"
    config_path = tmp_path / "cfg.json"
    config_path.write_text(json.dumps(config), encoding="utf-8")
    return str(config_path)


def test_recent_menu_empty_shows_disabled_hint(qtbot, tmp_path, monkeypatch):
    """Without stored paths the submenu shows one disabled hint action"""
    window = make_window(qtbot, tmp_path, monkeypatch)
    actions = window.menus.recent_menu.actions()
    assert len(actions) == 1
    assert not actions[0].isEnabled()


def test_recent_menu_lists_stored_paths(qtbot, tmp_path, monkeypatch):
    """Stored paths become enabled actions, most recent first"""
    window = make_window(qtbot, tmp_path, monkeypatch)
    window.recent_configs.remember("C:/b.json")
    window.recent_configs.remember("C:/a.json")
    window.rebuild_recent_menu()
    texts = [action.text() for action in window.menus.recent_menu.actions()]
    assert texts == ["C:/a.json", "C:/b.json"]
    assert all(action.isEnabled() for action in window.menus.recent_menu.actions())


def test_open_recent_loads_config_and_remembers(qtbot, tmp_path, monkeypatch):
    """A recent entry loads the config into widgets and moves to the top"""
    window = make_window(qtbot, tmp_path, monkeypatch)
    monkeypatch.setattr(window.logic, "check_host", lambda is_prod, instance: None)
    config_path = write_config(window, tmp_path)
    window.recent_configs.remember("C:/older.json")
    window.rebuild_recent_menu()

    window.open_recent(config_path)

    line_edits = window.main_window.configuration.ui_elements.line_edits
    assert line_edits.prod.host.text() == "engine-host"
    assert line_edits.prod.engine.currentText() == "postgres"
    credentials = window.main_window.configuration.variables.sql_variables.prod.credentials
    assert credentials.engine == "postgres"
    assert window.recent_configs.paths() == [config_path, "C:/older.json"]
    texts = [action.text() for action in window.menus.recent_menu.actions()]
    assert texts == [config_path, "C:/older.json"]


def test_load_properties_remembers_dialog_choice(qtbot, tmp_path, monkeypatch):
    """Opening via the dialog also lands in the recent list"""
    window = make_window(qtbot, tmp_path, monkeypatch)
    monkeypatch.setattr(window.logic, "check_host", lambda is_prod, instance: None)
    config_path = write_config(window, tmp_path)
    monkeypatch.setattr(
        QFileDialog,
        "getOpenFileName",
        staticmethod(lambda *args, **kwargs: (config_path, "")),
    )

    window.load_properties()

    line_edits = window.main_window.configuration.ui_elements.line_edits
    assert line_edits.prod.host.text() == "engine-host"
    assert window.recent_configs.paths() == [config_path]
    assert [action.text() for action in window.menus.recent_menu.actions()] == [config_path]


def test_open_recent_invalid_file_does_not_remember(qtbot, tmp_path, monkeypatch):
    """A failed load keeps the recent list and widgets untouched"""
    window = make_window(qtbot, tmp_path, monkeypatch)
    patch_warning_recorder(monkeypatch, "main_file.QMessageBox.warning")
    broken = tmp_path / "broken.json"
    broken.write_text("{not json", encoding="utf-8")
    window.recent_configs.remember("C:/kept.json")

    window.open_recent(str(broken))

    assert window.recent_configs.paths() == ["C:/kept.json"]
    line_edits = window.main_window.configuration.ui_elements.line_edits
    assert line_edits.prod.host.text() == ""


def test_engine_combobox_default_and_load(qtbot, tmp_path, monkeypatch):
    """Engine combobox defaults to mysql and follows loaded config values"""
    window = make_window(qtbot, tmp_path, monkeypatch)
    monkeypatch.setattr(window.logic, "check_host", lambda is_prod, instance: None)
    line_edits = window.main_window.configuration.ui_elements.line_edits
    assert line_edits.prod.engine.currentText() == "mysql"

    config_path = write_config(window, tmp_path)
    window.open_recent(config_path)
    assert line_edits.test.engine.currentText() == "mysql"
    assert line_edits.prod.engine.currentText() == "postgres"


def test_recent_list_caps_at_max_entries(qtbot, tmp_path, monkeypatch):
    """Recent list caps at MAX_RECENT_CONFIGS entries, newest first"""
    window = make_window(qtbot, tmp_path, monkeypatch)
    for index in range(8):
        window.recent_configs.remember(f"C:/cfg{index}.json")
    assert len(window.recent_configs.paths()) == MAX_RECENT_CONFIGS
    assert window.recent_configs.paths()[0] == "C:/cfg7.json"


def test_open_recent_missing_file_warns(qtbot, tmp_path, monkeypatch):
    """A missing recent file warns with a box and keeps the list and form"""
    window = make_window(qtbot, tmp_path, monkeypatch)
    warnings_box = patch_warning_recorder(monkeypatch, "main_file.QMessageBox.warning")
    window.recent_configs.remember("C:/kept.json")

    window.open_recent("C:/definitely-missing.json")

    assert len(warnings_box) == 1
    assert "not found" in warnings_box[0][2]
    assert window.recent_configs.paths() == ["C:/kept.json"]
    line_edits = window.main_window.configuration.ui_elements.line_edits
    assert line_edits.prod.host.text() == ""


def test_open_recent_unknown_engine_falls_back_to_mysql(qtbot, tmp_path, monkeypatch):
    """An unknown configured engine becomes mysql in widget and credentials"""
    window = make_window(qtbot, tmp_path, monkeypatch)
    monkeypatch.setattr(window.logic, "check_host", lambda is_prod, instance: None)
    config = config_serialization.save_configuration(window.main_window.configuration.variables)
    config["prod.engine"] = "oracle"
    config_path = tmp_path / "oracle.json"
    config_path.write_text(json.dumps(config), encoding="utf-8")

    window.open_recent(str(config_path))

    line_edits = window.main_window.configuration.ui_elements.line_edits
    assert line_edits.prod.engine.currentText() == "mysql"
    credentials = window.main_window.configuration.variables.sql_variables.prod.credentials
    assert credentials.engine == "mysql"
