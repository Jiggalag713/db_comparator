"""Module contains tests for LineEditsLogic pure logic (no Qt dialogs)"""

from configuration.variables import Variables
from ui_logic.line_edits import LineEditsLogic


def make_logic():
    """Returns LineEditsLogic instance on fresh Variables"""
    return LineEditsLogic(Variables())


def test_get_all_columns_uses_included_when_present():
    """Included tables take precedence as source of columns"""
    logic = make_logic()
    logic.sql_variables.tables.included = {"t1": ["c2", "c1"]}
    logic.sql_variables.tables.all = {"t1": ["c1", "c2"], "t2": ["c3"]}
    assert logic.get_all_columns() == ["t1.c1", "t1.c2"]


def test_get_all_columns_drops_excluded_from_all():
    """Without included tables, excluded tables are dropped from all"""
    logic = make_logic()
    logic.sql_variables.tables.all = {"t1": ["c1"], "t2": ["c3"]}
    logic.sql_variables.tables.excluded = {"t2": ["c3"]}
    assert logic.get_all_columns() == ["t1.c1"]


def test_get_all_columns_sorted_and_prefixed():
    """Columns are prefixed with table name and sorted across tables"""
    logic = make_logic()
    logic.sql_variables.tables.all = {"tb": ["z", "a"], "ta": ["m"]}
    assert logic.get_all_columns() == ["ta.m", "tb.a", "tb.z"]


def test_get_selected_excluded_tables_without_reflection():
    """Empty reflection on either side returns empty list without dialog"""
    logic = make_logic()
    assert logic.get_selected_excluded_tables() == []
    logic.sql_variables.prod.tables = {"t1": ["c1"]}
    assert logic.get_selected_excluded_tables() == []


def test_get_selected_included_tables_without_reflection():
    """Empty reflection on either side returns empty list without dialog"""
    logic = make_logic()
    logic.sql_variables.prod.tables = {"t1": ["c1"]}
    assert logic.get_selected_included_tables() == []


def test_set_db_without_databases_returns_empty():
    """Empty database list yields empty selection"""
    assert LineEditsLogic.set_db([], "db1") == ""
