"""Tests of LineEditsLogic dialog flows with real stores (views faked)"""

import pytest

from qt_support import SKIP_REASON, qapplication_supported

from configuration.variables import Variables
from ui_logic import line_edits
from ui_logic.line_edits import LineEditsLogic

pytestmark = [
    pytest.mark.ui,
    pytest.mark.skipif(not qapplication_supported(), reason=SKIP_REASON),
    pytest.mark.usefixtures("qapp"),
]


def make_logic():
    """Returns LineEditsLogic with both sides reflected"""
    logic = LineEditsLogic(Variables())
    logic.sql_variables.prod.tables = {"t1": ["c1"], "t2": ["c2"]}
    logic.sql_variables.test.tables = {"t1": ["c1"], "t2": ["c2"]}
    logic.sql_variables.tables.all = {"t1": ["c1"], "t2": ["c2"]}
    return logic


class StubDialog:
    """Dialog class stub: records constructor args; exec_() auto-confirms (#148).

    Patched over the real view class, so isinstance checks keep working.
    Class attributes carry the canned outcome (what the user would pick)."""

    instances: list["StubDialog"] = []
    selected_items: list[str] = []
    selected_db = ""

    def __init__(self, *args):
        self.args = args
        StubDialog.instances.append(self)

    def exec_(self):
        """No-op: the canned outcome is already set"""

    def clear_all(self):
        """Resets the canned outcome, mirroring the real dialog API"""
        StubDialog.selected_items = []
        StubDialog.selected_db = ""


def test_get_selected_excluded_tables_opens_dialog(monkeypatch):
    """Excluded tables dialog is opened with all tables and unchecked selection"""
    logic = make_logic()
    StubDialog.instances.clear()
    StubDialog.selected_items = ["t1"]

    monkeypatch.setattr(line_edits, "ClickableItemsView", StubDialog)
    assert logic.get_selected_excluded_tables() == ["t1"]
    tables, selected, _hard_excluded, mode = StubDialog.instances[0].args
    assert tables == {"t1": ["c1"], "t2": ["c2"]}
    assert selected == []
    assert mode is False


def test_get_selected_included_tables_opens_dialog(monkeypatch):
    """Included tables dialog is opened with include mode enabled"""
    logic = make_logic()
    logic.sql_variables.tables.included = {"t2": ["c2"]}
    StubDialog.instances.clear()
    StubDialog.selected_items = ["t2"]

    monkeypatch.setattr(line_edits, "ClickableItemsView", StubDialog)
    assert logic.get_selected_included_tables() == ["t2"]
    _tables, selected, _hard_excluded, mode = StubDialog.instances[0].args
    assert selected == ["t2"]
    assert mode is True


def test_get_selected_excluded_columns_opens_dialog(monkeypatch):
    """Excluded columns dialog receives prefixed columns of all tables"""
    logic = make_logic()
    StubDialog.instances.clear()
    StubDialog.selected_items = ["t1.c1"]

    monkeypatch.setattr(line_edits, "ClickableItemsView", StubDialog)
    logic.sql_variables.columns.excluded = ["t2.c2"]
    assert logic.get_selected_excluded_columns() == ["t1.c1"]
    columns, selected = StubDialog.instances[0].args
    assert columns == ["t1.c1", "t2.c2"]
    assert selected == ["t2.c2"]


def test_set_db_opens_radiobutton_dialog(monkeypatch):
    """Database selection dialog is opened and its choice is returned"""
    StubDialog.instances.clear()
    StubDialog.selected_db = "db2"

    monkeypatch.setattr(line_edits, "RadiobuttonItemsView", StubDialog)
    assert LineEditsLogic.set_db(["db1", "db2"], "db1") == "db2"
    assert StubDialog.instances[0].args == (["db1", "db2"], "db1")
