"""Tests of line-edit to store wiring (V4 regression guards) and UIElements toggle"""

from types import SimpleNamespace

import pytest

from PyQt5.QtWidgets import QLineEdit

from qt_support import SKIP_REASON, qapplication_supported

from configuration.main_config import Configuration
from configuration.ui_config import UIElements
from configuration.variables import Variables

pytestmark = [
    pytest.mark.ui,
    pytest.mark.skipif(not qapplication_supported(), reason=SKIP_REASON),
    pytest.mark.usefixtures("qapp"),
]


def make_configuration(variables, included_tables=None, excluded_tables=None):
    """Returns Configuration instance without Qt UIElements constructor.
    When included/excluded widgets are passed, they are attached as a
    ui_elements stub, because product code (disable_exclude) reads them."""
    configuration = Configuration.__new__(Configuration)
    configuration.__dict__.update(
        {
            "variables": variables,
            "logger": variables.sql_variables.logger,
        }
    )
    if included_tables is not None and excluded_tables is not None:
        configuration.ui_elements = SimpleNamespace(  # type: ignore[assignment]
            line_edits=SimpleNamespace(
                included_tables=included_tables, excluded_tables=excluded_tables
            )
        )
    return configuration


def test_tables_typing_updates_stores(qtbot):
    """Typing into included/excluded/columns line edits updates the stores (V4).
    Excluded is typed into FIRST: once included is non-empty,
    disable_exclude disables the excluded widget and Qt drops its key events."""
    variables = Variables()
    included, excluded, columns = QLineEdit(), QLineEdit(), QLineEdit()
    configuration = make_configuration(variables, included, excluded)
    configuration.connect_other_line_edits(included, excluded, columns)
    qtbot.keyClicks(excluded, "third")
    qtbot.keyClicks(included, "first, second")
    qtbot.keyClicks(columns, "t.col, d.col")
    assert variables.sql_variables.tables.included == {"first": [], "second": []}
    assert variables.sql_variables.columns.excluded == ["t.col", "d.col"]
    assert variables.sql_variables.tables.excluded == {"third": []}


def test_included_typing_disables_excluded(qtbot):
    """Non-empty included list disables excluded line edit (V4)"""
    variables = Variables()
    included, excluded, columns = QLineEdit(), QLineEdit(), QLineEdit()
    configuration = make_configuration(variables, included, excluded)
    configuration.connect_other_line_edits(included, excluded, columns)
    qtbot.keyClicks(included, "first")
    assert not excluded.isEnabled()
    included.clear()
    assert excluded.isEnabled()


def test_sql_credentials_typing_updates_store(qtbot):
    """Typing into sql line edits updates credentials store"""
    widgets = SimpleNamespace(
        host=QLineEdit(), port=QLineEdit(), user=QLineEdit(), password=QLineEdit(), base=QLineEdit()
    )
    credentials = SimpleNamespace()
    configuration = make_configuration(Variables())
    configuration.connect_sql_related_line_edits(widgets, credentials)
    qtbot.keyClicks(widgets.host, "myhost")
    qtbot.keyClicks(widgets.port, "3306")
    assert credentials.host == "myhost"
    assert credentials.port == "3306"


def test_sql_credentials_comma_joined_back_to_string(qtbot):
    """Comma-separated credential input is stored as a single string"""
    widgets = SimpleNamespace(
        host=QLineEdit(), port=QLineEdit(), user=QLineEdit(), password=QLineEdit(), base=QLineEdit()
    )
    credentials = SimpleNamespace()
    configuration = make_configuration(Variables())
    configuration.connect_sql_related_line_edits(widgets, credentials)
    qtbot.keyClicks(widgets.host, "a,b")
    assert credentials.host == "a,b"
    assert not isinstance(credentials.host, list)


def test_uielements_smoke_and_hidden_options():
    """UIElements constructs with default state; dead options (issue #103)
    are kept for config round-trip but stay out of the main grid"""
    elements = UIElements()
    check_schema = elements.checkboxes.get("check_schema")
    check_entities = elements.checkboxes.get("check_entities")
    check_reports = elements.checkboxes.get("check_reports")
    assert check_schema is not None and check_entities is not None
    assert check_reports is not None
    assert check_schema.isChecked()
    for widget in (check_entities, check_reports, *elements.radio_buttons.values()):
        assert elements.positions.grid.indexOf(widget) == -1
    assert elements.positions.grid.indexOf(check_schema) != -1
