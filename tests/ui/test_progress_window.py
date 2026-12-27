"""Tests of ProgressWindow and ComparingThread interaction (V2 regression guards)"""

import logging
import os
import threading
from types import SimpleNamespace

import pytest

from PyQt5.QtGui import QCloseEvent
from PyQt5.QtWidgets import QDialog, QLabel, QProgressBar

from qt_support import SKIP_REASON, qapplication_supported

from configuration import localization
from configuration.variables import Variables
from custom_ui_elements.progress_window import ComparingThread, ProgressWindow

pytestmark = [
    pytest.mark.ui,
    pytest.mark.skipif(not qapplication_supported(), reason=SKIP_REASON),
    pytest.mark.usefixtures("qapp"),
]


def make_variables(monkeypatch, tmp_path, compare_list):
    """Returns real Variables wired to tmp_path and fake compare functions"""
    monkeypatch.setenv("COMPARATOR_RESULTS_DIR", str(tmp_path / "results"))
    variables = Variables()
    directories = variables.system_config.directories
    # write_to_file concatenates f'{result_dir}{safe_table}.html',
    # so directory values must end with a separator (product contract)
    directories.metadata_dir = str(tmp_path) + os.sep
    directories.data_dir = str(tmp_path) + os.sep
    variables.default_values.checks_customization.update({"check_schema": True})
    variables.default_values.selected_schema_columns = ["a"]
    monkeypatch.setattr(variables.sql_variables.tables, "get_compare", lambda: compare_list)
    monkeypatch.setattr(
        variables.sql_variables,
        "compare_table_metadata",
        lambda table, columns: (["a"], [(1,)]),
    )
    monkeypatch.setattr(
        variables.sql_variables,
        "compare_data",
        lambda table, excluded_columns=None: (["a"], [(1,)]),
    )
    return variables


def test_comparing_thread_passes_progress_window(monkeypatch, tmp_path):
    """ComparingThread passes its progress_window into start() (V2)"""
    calls = []
    monkeypatch.setattr(
        "custom_ui_elements.progress_window.start",
        lambda variables, progress_window=None: calls.append((variables, progress_window)),
    )
    variables = make_variables(monkeypatch, tmp_path, [])
    thread = ComparingThread(variables, "window-marker")
    thread.run()  # synchronous call, no event loop needed
    assert calls == [(variables, "window-marker")]


def test_comparing_thread_catches_exceptions(monkeypatch, tmp_path):
    """ComparingThread.run must not crash the thread when start() raises (U5)"""
    labels = []

    def broken_start(variables, progress_window=None):
        raise RuntimeError("attach failed")

    monkeypatch.setattr("custom_ui_elements.progress_window.start", broken_start)
    variables = make_variables(monkeypatch, tmp_path, [])
    window = SimpleNamespace(set_result_label=lambda text, link: labels.append(text))
    thread = ComparingThread(variables, window)
    thread.run()  # must return instead of raising
    assert labels == ["Comparing failed, see logs..."]


def test_comparing_thread_clears_stale_cancel_flag(monkeypatch, tmp_path):
    """run() resets a cancel flag left over from a previous run (#107 review)"""
    calls = []
    monkeypatch.setattr(
        "custom_ui_elements.progress_window.start",
        lambda variables, progress_window=None: calls.append(variables),
    )
    variables = make_variables(monkeypatch, tmp_path, [])
    variables.cancel_event.set()
    thread = ComparingThread(variables, "window-marker")
    thread.run()
    assert calls == [variables]
    assert not variables.cancel_event.is_set()


def test_progress_window_updates_bars_and_enables_ok(qtbot, monkeypatch, tmp_path):
    """After thread finishes both bars show 100%, OK is enabled,
    result label carries the report link, report file is written (V2)"""
    variables = make_variables(monkeypatch, tmp_path, ["first"])
    window = ProgressWindow(variables, True)
    qtbot.addWidget(window)
    qtbot.waitUntil(lambda: window.progress_schema.value() == 100)
    qtbot.waitUntil(lambda: window.progress_data.value() == 100)
    # OK is enabled by finish_comparing only after the thread fully returns;
    # bars reach 100% earlier (summary/index writes still pending), so wait.
    qtbot.waitUntil(window.btn_ok.isEnabled)
    assert "wrote to" in window.result_label.text()
    assert (tmp_path / "first.html").exists()


def test_progress_window_schema_bar_hidden_without_check_schema(qtbot, monkeypatch, tmp_path):
    """Schema bar never advances and is hidden when check_schema is disabled.
    QProgressBar starts at -1 on some Qt builds and no schema signal ever
    fires here, so the value must stay <= 0."""
    variables = make_variables(monkeypatch, tmp_path, ["first"])
    variables.default_values.checks_customization.update({"check_schema": False})
    window = ProgressWindow(variables, False)
    qtbot.addWidget(window)
    qtbot.waitUntil(lambda: window.progress_data.value() == 100)
    assert not window.progress_schema.isVisible()
    assert window.progress_schema.value() <= 0


def test_close_cancels_running_comparison():
    """Closing the window while comparing runs requests cancellation (#107)"""
    window = ProgressWindow.__new__(ProgressWindow)  # pylint: disable=no-value-for-parameter
    window.comparing_thread = type("FakeThread", (), {"isRunning": lambda self: True})()
    # type stub instead of real Variables; closeEvent only reads cancel_event
    window.variables = SimpleNamespace(cancel_event=threading.Event())  # type: ignore[assignment]
    window.logger = logging.getLogger("test_progress_window")
    event = QCloseEvent()
    window.closeEvent(event)
    assert event.isAccepted()
    assert window.variables.cancel_event.is_set()
    window.comparing_thread = type("FakeThread", (), {"isRunning": lambda self: False})()
    window.variables.cancel_event.clear()
    event = QCloseEvent()
    window.closeEvent(event)
    assert event.isAccepted()
    assert not window.variables.cancel_event.is_set()


def test_progress_setters_translate_at_boundary(qtbot):
    """Setters wrap incoming text with tr(), so known strings land
    translated on the labels; unknown dynamic strings stay as-is (#142)"""
    window = ProgressWindow.__new__(ProgressWindow)  # pylint: disable=no-value-for-parameter
    QDialog.__init__(window)  # initialize the Qt part without running the product constructor
    window.progress_schema = QProgressBar()
    window.progress_data = QProgressBar()
    window.schema_label = QLabel()
    window.data_label = QLabel()
    window.result_label = QLabel()
    window.inventory_label = QLabel()
    window.index_label = QLabel()
    window.connect_signals()
    qtbot.addWidget(window.progress_schema)
    qtbot.addWidget(window.progress_data)
    qtbot.addWidget(window.schema_label)
    qtbot.addWidget(window.data_label)
    qtbot.addWidget(window.result_label)
    qtbot.addWidget(window.inventory_label)
    qtbot.addWidget(window.index_label)
    localization.set_language("ru")
    try:
        window.set_schema_label("Schema checking")
        window.set_data_label("Data checking")
        window.set_result_label("Comparing failed, see logs...", False)
        window.set_inventory_label("Dynamic inventory text", True)
    finally:
        localization.set_language("en")
    assert window.schema_label.text() == "Проверка схемы"
    assert window.data_label.text() == "Проверка данных"
    assert window.result_label.text() == "Сравнение не удалось, смотрите логи..."
    assert window.inventory_label.text() == "Dynamic inventory text"
