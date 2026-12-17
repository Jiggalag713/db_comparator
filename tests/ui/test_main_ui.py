"""Smoke test of the main application window construction"""

import pytest

from qt_support import SKIP_REASON, qapplication_supported

from main_file import MainWindow

pytestmark = [
    pytest.mark.ui,
    pytest.mark.skipif(not qapplication_supported(), reason=SKIP_REASON),
]


def test_main_window_smoke(qtbot, monkeypatch, tmp_path):
    """MainWindow constructs fully: central widget, title, logic, line edits
    logic, menu and start button all in place"""
    monkeypatch.setenv("COMPARATOR_RESULTS_DIR", str(tmp_path / "results"))
    main_window = MainWindow()
    qtbot.addWidget(main_window)
    assert main_window.centralWidget() is main_window.main_window
    assert main_window.windowTitle() == "db_comparator"
    assert main_window.logic is not None
    assert main_window.line_edits_logic is not None
    assert main_window.menu_bar is not None
    assert main_window.main_window.configuration.ui_elements.buttons.btn_set_configuration
