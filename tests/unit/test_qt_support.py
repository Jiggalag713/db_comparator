"""Tests of the Qt support helpers (bundled plugin path resolution)"""

# pylint: disable=protected-access

import os
from types import SimpleNamespace

import qt_support


def _make_spec(base):
    """Builds a fake ModuleSpec with the given submodule search location"""
    return SimpleNamespace(submodule_search_locations=[str(base)])


def test_bundled_plugin_dir_found(tmp_path, monkeypatch):
    """Resolves <PyQt5>/Qt5/plugins when the wheel layout exists"""
    package_dir = tmp_path / "PyQt5"
    (package_dir / "Qt5" / "plugins").mkdir(parents=True)
    monkeypatch.setattr(
        qt_support.importlib.util, "find_spec", lambda _name: _make_spec(package_dir)
    )
    expected = str(package_dir / "Qt5" / "plugins")
    assert qt_support._bundled_wheel_plugin_dir() == expected


def test_bundled_plugin_dir_without_pyqt5(monkeypatch):
    """Returns None when PyQt5 is not installed"""
    monkeypatch.setattr(qt_support.importlib.util, "find_spec", lambda _name: None)
    assert qt_support._bundled_wheel_plugin_dir() is None


def test_bundled_plugin_dir_missing_layout(tmp_path, monkeypatch):
    """Returns None when the expected wheel layout does not exist (system install)"""
    monkeypatch.setattr(qt_support.importlib.util, "find_spec", lambda _name: _make_spec(tmp_path))
    assert qt_support._bundled_wheel_plugin_dir() is None


def test_qapplication_supported_respects_existing_plugin_path(tmp_path, monkeypatch):
    """qapplication_supported does not override an existing QT_PLUGIN_PATH"""
    package_dir = tmp_path / "PyQt5"
    (package_dir / "Qt5" / "plugins").mkdir(parents=True)
    monkeypatch.setattr(
        qt_support.importlib.util, "find_spec", lambda _name: _make_spec(package_dir)
    )
    monkeypatch.setenv("QT_PLUGIN_PATH", "custom-path")
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    qt_support.qapplication_supported.cache_clear()
    try:
        qt_support.qapplication_supported()
        assert os.environ["QT_PLUGIN_PATH"] == "custom-path"
    finally:
        qt_support.qapplication_supported.cache_clear()
