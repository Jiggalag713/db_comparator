"""Tests of the File → Language menu switching (issue #142)"""

import pytest

from qt_support import SKIP_REASON, qapplication_supported
from ui_test_helpers import make_main_window

from configuration import localization

pytestmark = [
    pytest.mark.ui,
    pytest.mark.skipif(not qapplication_supported(), reason=SKIP_REASON),
    pytest.mark.usefixtures("qapp"),
]


def test_language_menu_exists_and_checkable(qtbot, tmp_path, monkeypatch):
    """The File menu contains a Language submenu with two checkable
    native-named actions, exactly one of them checked at startup"""
    window = make_main_window(qtbot, tmp_path, monkeypatch)
    menu = window.menus.language_menu
    en_action, ru_action = window.menus.lang_en_action, window.menus.lang_ru_action
    assert menu is not None
    assert en_action is not None and ru_action is not None
    # Language names stay native and are never translated
    assert [action.text() for action in menu.actions()] == ["English", "Русский"]
    assert en_action.isCheckable() and ru_action.isCheckable()
    assert en_action.isChecked()
    assert not ru_action.isChecked()


def test_menu_switch_to_russian_updates_ui_and_config(qtbot, tmp_path, monkeypatch):
    """Choosing Русский translates the main window, the advanced singleton
    window and stores the choice in default_values.language"""
    window = make_main_window(qtbot, tmp_path, monkeypatch)
    ru_action = window.menus.lang_ru_action
    assert ru_action is not None
    variables = window.main_window.configuration.variables
    ui = window.main_window.configuration.ui_elements
    try:
        ru_action.trigger()
        assert localization.current_language() == "ru"
        assert variables.default_values.language == "ru"
        assert window.menus.language_menu is not None
        assert window.menus.language_menu.title() == "&Язык"
        assert ui.labels.included_tables.text() == "Включённые таблицы:"
        assert ui.buttons.btn_clear_all.text() == "Очистить всё"
        assert window.main_window.advanced_settings.windowTitle() == "Дополнительные настройки"
    finally:
        localization.set_language("en")


def test_menu_switch_back_to_english_restores_texts(qtbot, tmp_path, monkeypatch):
    """Switching back to English restores the original texts and config value"""
    window = make_main_window(qtbot, tmp_path, monkeypatch)
    en_action, ru_action = window.menus.lang_en_action, window.menus.lang_ru_action
    assert en_action is not None and ru_action is not None
    ui = window.main_window.configuration.ui_elements
    try:
        ru_action.trigger()
        en_action.trigger()
        assert localization.current_language() == "en"
        assert window.main_window.configuration.variables.default_values.language == "en"
        assert ui.labels.included_tables.text() == "Included tables:"
        assert window.main_window.advanced_settings.windowTitle() == "Advanced settings"
    finally:
        localization.set_language("en")


def test_config_load_applies_saved_language_and_menu_state(qtbot, tmp_path, monkeypatch):
    """A config saved with language 'ru' translates the UI on load and moves
    the Language menu checkmark (File → Open path)"""
    window = make_main_window(qtbot, tmp_path, monkeypatch)
    monkeypatch.setattr(window.logic, "check_host", lambda is_prod, instance: None)
    variables = window.main_window.configuration.variables
    assert window.menus.lang_en_action is not None and window.menus.lang_ru_action is not None
    try:
        variables.default_values.language = "ru"
        window.apply_config_file()
        assert localization.current_language() == "ru"
        ui = window.main_window.configuration.ui_elements
        assert ui.labels.included_tables.text() == "Включённые таблицы:"
        assert window.menus.lang_ru_action.isChecked()
        variables.default_values.language = "en"
        window.apply_config_file()
        assert (
            window.main_window.configuration.ui_elements.labels.included_tables.text()
            == "Included tables:"
        )
        assert window.menus.lang_en_action.isChecked()
    finally:
        localization.set_language("en")
