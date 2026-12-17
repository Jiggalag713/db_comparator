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


def test_get_selected_excluded_tables_opens_dialog(monkeypatch):
    """Excluded tables dialog is opened with all tables and unchecked selection"""
    logic = make_logic()
    init_args = []

    class FakeTablesView:  # pylint: disable=too-few-public-methods
        """ClickableItemsView stub with canned selection"""

        def __init__(self, tables, selected, hard_excluded, mode):
            init_args.append((tables, selected, hard_excluded, mode))
            self.selected_items = ["t1"]

        def exec_(self):
            """No-op: dialog auto-confirmed"""

    monkeypatch.setattr(line_edits, "ClickableItemsView", FakeTablesView)
    assert logic.get_selected_excluded_tables() == ["t1"]
    tables, selected, _hard_excluded, mode = init_args[0]
    assert tables == {"t1": ["c1"], "t2": ["c2"]}
    assert selected == []
    assert mode is False


def test_get_selected_included_tables_opens_dialog(monkeypatch):
    """Included tables dialog is opened with include mode enabled"""
    logic = make_logic()
    logic.sql_variables.tables.included = {"t2": ["c2"]}
    init_args = []

    class FakeTablesView:  # pylint: disable=too-few-public-methods
        """ClickableItemsView stub with canned selection"""

        def __init__(self, tables, selected, hard_excluded, mode):
            init_args.append((tables, selected, hard_excluded, mode))
            self.selected_items = ["t2"]

        def exec_(self):
            """No-op: dialog auto-confirmed"""

    monkeypatch.setattr(line_edits, "ClickableItemsView", FakeTablesView)
    assert logic.get_selected_included_tables() == ["t2"]
    _tables, selected, _hard_excluded, mode = init_args[0]
    assert selected == ["t2"]
    assert mode is True


def test_get_selected_excluded_columns_opens_dialog(monkeypatch):
    """Excluded columns dialog receives prefixed columns of all tables"""
    logic = make_logic()
    init_args = []

    class FakeColumnsView:  # pylint: disable=too-few-public-methods
        """ClickableItemsView stub with canned selection"""

        def __init__(self, columns, selected):
            init_args.append((columns, selected))
            self.selected_items = ["t1.c1"]

        def exec_(self):
            """No-op: dialog auto-confirmed"""

    monkeypatch.setattr(line_edits, "ClickableItemsView", FakeColumnsView)
    logic.sql_variables.columns.excluded = ["t2.c2"]
    assert logic.get_selected_excluded_columns() == ["t1.c1"]
    columns, selected = init_args[0]
    assert columns == ["t1.c1", "t2.c2"]
    assert selected == ["t2.c2"]


def test_set_db_opens_radiobutton_dialog(monkeypatch):
    """Database selection dialog is opened and its choice is returned"""
    init_args = []

    class FakeDbView:  # pylint: disable=too-few-public-methods
        """RadiobuttonItemsView stub with canned choice"""

        def __init__(self, dbs, selected_db):
            init_args.append((dbs, selected_db))
            self.selected_db = "db2"

        def exec_(self):
            """No-op: dialog auto-confirmed"""

    monkeypatch.setattr(line_edits, "RadiobuttonItemsView", FakeDbView)
    assert LineEditsLogic.set_db(["db1", "db2"], "db1") == "db2"
    assert init_args == [(["db1", "db2"], "db1")]
