"""Tests of ClickableItemsView model/view behaviour (V10 regression guards)"""
import pytest

from qt_support import qapplication_supported

from custom_ui_elements.clickable_item_view import ClickableItemsView

pytestmark = [
    pytest.mark.skipif(not qapplication_supported(),
                       reason='QApplication is not available in this environment'),
    pytest.mark.usefixtures('qapp'),
]


def make_dialog():
    """Returns ClickableItemsView with two tables, 'a' pre-selected"""
    return ClickableItemsView({'b': ['1'], 'a': ['2']}, ['a'], None, False)


def item_by_text(dialog, text):
    """Returns model item with the given text"""
    for idx in range(dialog.model.rowCount()):
        item = dialog.model.item(idx, 0)
        if item.text() == text:
            return item
    return None


def test_init_sorts_and_checks_selected():
    """Constructor sorts items and checks pre-selected ones;
    visible view uses the same model as the dialog (V10)"""
    dialog = make_dialog()
    assert [dialog.model.item(idx, 0).text() for idx in range(2)] == ['a', 'b']
    assert item_by_text(dialog, 'a').checkState() == 2
    assert item_by_text(dialog, 'b').checkState() == 0
    assert dialog.view.model() is dialog.model


def test_ok_pressed_reads_visible_model():
    """OK collects checked items from the visible model (V10)"""
    dialog = make_dialog()
    item_by_text(dialog, 'a').setCheckState(0)
    item_by_text(dialog, 'b').setCheckState(2)
    dialog.ok_pressed()
    assert dialog.selected_items == ['b']


def test_clear_all_pending_until_ok():
    """Clear all only unchecks visible items; wipe applies on OK,
    Cancel discards it (V10)"""
    dialog = make_dialog()
    dialog.clear_all()
    assert item_by_text(dialog, 'a').checkState() == 0
    assert dialog.selected_items == ['a']
    dialog.cancel_pressed()
    assert dialog.selected_items == ['a']


def test_clear_all_then_recheck_then_ok():
    """Re-selections after Clear all are not lost on OK (V10)"""
    dialog = make_dialog()
    dialog.clear_all()
    item_by_text(dialog, 'a').setCheckState(2)
    dialog.ok_pressed()
    assert dialog.selected_items == ['a']


def test_hard_excluded_item_disabled():
    """Hard-excluded tables are disabled and carry a reason tooltip"""
    dialog = ClickableItemsView({'b': ['1'], 'a': ['2']}, [],
                                {'b': 'columns differ'}, False)
    item = item_by_text(dialog, 'b')
    assert not item.isEnabled()
    assert item.toolTip() == 'columns differ'
