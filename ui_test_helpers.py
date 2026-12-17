"""Shared helpers for UI tests building the real main window"""

from main_file import MainWindow


def set_results_dir(monkeypatch, tmp_path) -> None:
    """Points result directories inside tmp_path"""
    monkeypatch.setenv("COMPARATOR_RESULTS_DIR", str(tmp_path / "results"))


def make_main_window(qtbot, tmp_path, monkeypatch) -> MainWindow:
    """Builds the real main window with result directories inside tmp_path"""
    set_results_dir(monkeypatch, tmp_path)
    window = MainWindow()
    qtbot.addWidget(window)
    return window


def status_bar(window: MainWindow):
    """Returns the non-None status bar of the window"""
    assert window.status_bar is not None
    return window.status_bar


def patch_warning_recorder(monkeypatch, target: str) -> list:
    """Replaces QMessageBox.warning at the given dotted target with a recorder,
    returns the recorded calls"""
    calls = []

    def fake_warning(*args):
        """Records warning boxes"""
        calls.append(args)

    monkeypatch.setattr(target, fake_warning)
    return calls
