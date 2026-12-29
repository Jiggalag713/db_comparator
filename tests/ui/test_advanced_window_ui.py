"""Tests of AdvancedWindowLogic schema-columns dialog flows (views faked)"""

from types import SimpleNamespace

import pytest

from qt_support import SKIP_REASON, qapplication_supported

from configuration.variables import Variables
from custom_ui_elements.advanced_settings import AdvancedSettingsItem
from ui_logic import advanced_window_logic

pytestmark = [
    pytest.mark.ui,
    pytest.mark.skipif(not qapplication_supported(), reason=SKIP_REASON),
    pytest.mark.usefixtures("qapp"),
]


class StubSchemaView:
    """Callable ClickableItemsView stub: construction is recorded, exec_() auto-confirms (#148)"""

    def __init__(self, instances):
        self.instances = instances
        self.selected_items = []

    def __call__(self, columns, selected):
        self.instances.append({"columns": columns, "selected": selected})
        self.selected_items = list(selected)
        return self

    def exec_(self):
        """No-op: dialog auto-confirmed"""


def make_logic(qtbot, monkeypatch, instances):
    """Returns real AdvancedSettingsItem logic with ClickableItemsView stubbed"""
    variables = Variables()
    configuration = SimpleNamespace(variables=variables, logger=variables.system_config.logger)
    dialog = AdvancedSettingsItem(configuration)
    qtbot.addWidget(dialog)
    logic = dialog.advanced_logic

    view = StubSchemaView(instances)
    monkeypatch.setattr(advanced_window_logic, "ClickableItemsView", view)
    return logic


def test_set_schema_columns_uses_cached_columns_and_selection(qtbot, monkeypatch):
    """Cached schema columns are shown with pre-selected items; line edit and
    tooltip reflect the dialog result"""
    instances: list = []
    logic = make_logic(qtbot, monkeypatch, instances)
    logic.default_values.schema.columns = ["col1", "col2"]
    logic.default_values.schema.selected = ["col1"]

    logic.set_schema_columns()

    assert instances == [{"columns": ["col1", "col2"], "selected": ["col1"]}]
    assert logic.main_ui.line_edits.schema_columns.text() == "col1"
    assert logic.main_ui.line_edits.schema_columns.toolTip() == "col1"
    assert logic.default_values.schema.selected == ["col1"]


def test_set_schema_columns_without_selection_shows_all(qtbot, monkeypatch):
    """Empty selection falls back to the full column list in the dialog"""
    instances: list = []
    logic = make_logic(qtbot, monkeypatch, instances)
    logic.default_values.schema.columns = ["col1", "col2"]
    logic.default_values.schema.selected = []

    logic.set_schema_columns()

    assert instances == [{"columns": ["col1", "col2"], "selected": ["col1", "col2"]}]
    assert logic.main_ui.line_edits.schema_columns.text() == "col1,col2"
    assert logic.default_values.schema.selected == ["col1", "col2"]


def test_set_schema_columns_fetch_failure_warns(qtbot, monkeypatch):
    """Failed schema columns load warns the user and keeps the line edit empty"""
    instances: list = []
    logic = make_logic(qtbot, monkeypatch, instances)
    logic.default_values.schema.columns = []
    logic.default_values.schema.selected = []
    text_before = logic.main_ui.line_edits.schema_columns.text()

    warnings = []

    def fake_warning(*args):
        """Records warning boxes"""
        warnings.append(args)

    def raiser():
        """Imitates inspector failure"""
        raise RuntimeError("no inspector")

    monkeypatch.setattr(logic, "get_schema_columns", raiser)
    monkeypatch.setattr("ui_logic.advanced_window_logic.QMessageBox.warning", fake_warning)

    logic.set_schema_columns()

    assert len(warnings) == 1
    assert not instances
    assert logic.main_ui.line_edits.schema_columns.text() == text_before
