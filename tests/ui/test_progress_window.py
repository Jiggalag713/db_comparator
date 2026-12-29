"""Tests of ProgressWindow and ComparingThread interaction (V2 regression guards)"""

import os
import threading
from types import SimpleNamespace

import pytest

from PyQt5.QtCore import QThread

from qt_support import SKIP_REASON, qapplication_supported

from configuration import localization
from configuration.variables import Variables
from custom_ui_elements import progress_window as progress_window_module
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
    variables.default_values.schema.selected = ["a"]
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
    qtbot.waitUntil(lambda: window.widgets.progress_schema.value() == 100)
    qtbot.waitUntil(lambda: window.widgets.progress_data.value() == 100)
    # OK is enabled by finish_comparing only after the thread fully returns;
    # bars reach 100% earlier (summary/index writes still pending), so wait.
    qtbot.waitUntil(window.btn_ok.isEnabled)
    assert "wrote to" in window.widgets.result_label.text()
    assert (tmp_path / "first.html").exists()


def test_progress_window_schema_bar_hidden_without_check_schema(qtbot, monkeypatch, tmp_path):
    """Schema bar never advances and is hidden when check_schema is disabled.
    QProgressBar starts at -1 on some Qt builds and no schema signal ever
    fires here, so the value must stay <= 0."""
    variables = make_variables(monkeypatch, tmp_path, ["first"])
    variables.default_values.checks_customization.update({"check_schema": False})
    window = ProgressWindow(variables, False)
    qtbot.addWidget(window)
    qtbot.waitUntil(lambda: window.widgets.progress_data.value() == 100)
    assert not window.widgets.progress_schema.isVisible()
    assert window.widgets.progress_schema.value() <= 0


def make_busy_window(qtbot, monkeypatch, variables):
    """Builds a real ProgressWindow whose comparing thread idles blocked.

    The product constructor starts real comparing immediately; the thread
    factory is swapped for a blocked QThread, so the window stays 'running'
    without executing any comparison (issue #148). The test releases the
    thread via the returned event before it ends."""
    release = threading.Event()

    class BlockedComparingThread(QThread):
        """QThread that idles until the test releases it"""

        def __init__(self, _variables, _window):
            super().__init__()

        def run(self):
            """Idles until the test releases the window"""
            release.wait()

    monkeypatch.setattr(progress_window_module, "ComparingThread", BlockedComparingThread)
    window = ProgressWindow(variables, True)
    qtbot.addWidget(window)
    return window, release


def test_close_cancels_running_comparison(qtbot, monkeypatch):
    """Closing the window while comparing runs requests cancellation (#107)"""
    window, release = make_busy_window(qtbot, monkeypatch, Variables())
    assert window.comparing_thread.isRunning()
    window.reject()
    assert window.variables.cancel_event.is_set()
    release.set()
    qtbot.waitUntil(lambda: not window.comparing_thread.isRunning())


def test_close_while_idle_keeps_cancel_clear(qtbot, monkeypatch):
    """Closing the window after comparing finished does not set the flag (#107)"""
    window, release = make_busy_window(qtbot, monkeypatch, Variables())
    release.set()
    qtbot.waitUntil(lambda: not window.comparing_thread.isRunning())
    window.reject()
    assert not window.variables.cancel_event.is_set()


def test_progress_setters_translate_at_boundary(qtbot, monkeypatch):
    """Setters wrap incoming text with tr(), so known strings land
    translated on the labels; unknown dynamic strings stay as-is (#142)"""
    window, release = make_busy_window(qtbot, monkeypatch, Variables())
    localization.set_language("ru")
    try:
        window.set_schema_label("Schema checking")
        window.set_data_label("Data checking")
        window.set_result_label("Comparing failed, see logs...", False)
        window.set_inventory_label("Dynamic inventory text", True)
    finally:
        localization.set_language("en")
        release.set()
    assert window.widgets.schema_label.text() == "Проверка схемы"
    assert window.widgets.data_label.text() == "Проверка данных"
    assert window.widgets.result_label.text() == "Сравнение не удалось, смотрите логи..."
    assert window.widgets.inventory_label.text() == "Dynamic inventory text"
    qtbot.waitUntil(lambda: not window.comparing_thread.isRunning())
