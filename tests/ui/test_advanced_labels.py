"""Tests of advanced window labels tooltips"""

import pytest

from qt_support import SKIP_REASON, qapplication_supported

from ui_elements.advanced_labels import Labels

pytestmark = [
    pytest.mark.ui,
    pytest.mark.skipif(not qapplication_supported(), reason=SKIP_REASON),
    pytest.mark.usefixtures("qapp"),
]


def test_text_labels_have_tooltips():
    """Every text label gets a tooltip"""
    labels = Labels()
    labels.set_text_labels_tooltips()
    assert all(label.toolTip() for label in labels.text_labels.values())


def test_number_labels_have_tooltips():
    """Every number label gets a tooltip"""
    labels = Labels()
    labels.set_number_labels_tooltips()
    assert all(label.toolTip() for label in labels.number_labels.values())
