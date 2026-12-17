"""Tests of RadiobuttonItemsView behaviour in database selection dialog"""

import pytest

from qt_support import SKIP_REASON, qapplication_supported

from custom_ui_elements.radiobutton_items_view import RadiobuttonItemsView

pytestmark = [
    pytest.mark.ui,
    pytest.mark.skipif(not qapplication_supported(), reason=SKIP_REASON),
    pytest.mark.usefixtures("qapp"),
]


def button_by_text(view, text):
    """Returns radio button with the given text"""
    for button in view.button_group.buttons():
        if button.text() == text:
            return button
    return None


def test_init_creates_buttons_and_preselects():
    """One radio button per database, pre-selected one is checked"""
    view = RadiobuttonItemsView(["db1", "db2"], "db1")
    texts = sorted(button.text() for button in view.button_group.buttons())
    assert texts == ["db1", "db2"]
    assert button_by_text(view, "db1").isChecked()
    assert not button_by_text(view, "db2").isChecked()
    assert view.windowTitle() == "Select database"


def test_ok_pressed_saves_checked_database():
    """OK stores the checked database and closes the dialog"""
    view = RadiobuttonItemsView(["db1", "db2"], "db1")
    button_by_text(view, "db2").setChecked(True)
    view.ok_pressed()
    assert view.selected_db == "db2"
    assert not view.isVisible()


def test_ok_pressed_without_selection_keeps_previous():
    """OK with nothing checked keeps the previous selection"""
    view = RadiobuttonItemsView(["db1", "db2"], "db1")
    button_by_text(view, "db1").setChecked(False)
    view.ok_pressed()
    assert view.selected_db == "db1"


def test_cancel_pressed_discards_changes():
    """Cancel closes the dialog without saving the new selection"""
    view = RadiobuttonItemsView(["db1", "db2"], "db1")
    button_by_text(view, "db2").setChecked(True)
    view.cancel_pressed()
    assert view.selected_db == "db1"
