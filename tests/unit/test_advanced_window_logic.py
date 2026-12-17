"""Module contains tests for advanced settings window pure logic"""

# Fakes in this module mimic the Qt widget API, so camelCase method names and
# single-public-method classes are intentional.
# pylint: disable=invalid-name,too-few-public-methods

import logging
from types import SimpleNamespace

from sqlalchemy import create_engine

from configuration.default_variables import DefaultValues
from helpers.sql_helper import SqlCredentials
from ui_logic.advanced_window_logic import AdvancedWindowLogic

LOGGER = logging.getLogger("test_advanced_window_logic")


def make_self():
    """Returns minimal self stub for unbound method calls"""
    return SimpleNamespace(logger=LOGGER)


class FakeLineEdit:
    """Line edit stub with canned text"""

    def __init__(self, text):
        self._text = text

    def text(self):
        """Returns canned text"""
        return self._text


class FakeCombo:
    """Combo box stub with canned current text"""

    def currentText(self):
        """Returns canned text"""
        return "DEBUG"


def make_ok_self(constants, comparing_step="5"):
    """Returns self stub for ok_pressed with given constants store"""
    line_edits = SimpleNamespace(
        comparing_step=FakeLineEdit(comparing_step),
        depth_report_check=FakeLineEdit("3"),
        retry_attempts=FakeLineEdit("2"),
        table_timeout=FakeLineEdit("10"),
        strings_amount=FakeLineEdit("100"),
        schema_columns=FakeLineEdit("a, b ,c"),
        path_to_logs=FakeLineEdit("/logs"),
    )
    closed = []
    self_stub = SimpleNamespace(
        main_ui=SimpleNamespace(combo_boxes=FakeCombo(), line_edits=line_edits),
        system_config=SimpleNamespace(logging_level=0, path_to_logs=""),
        default_values=SimpleNamespace(constants=constants, selected_schema_columns=[]),
        advanced_window=SimpleNamespace(close=lambda: closed.append(True)),
        logger=LOGGER,
    )

    def _parse_int(value, store, key):
        """Delegates to the real parse_int with the stub as self"""
        return AdvancedWindowLogic.parse_int(self_stub, value, store, key)  # type: ignore[arg-type]

    self_stub.set_logging_level = AdvancedWindowLogic.set_logging_level
    self_stub.parse_int = _parse_int
    return self_stub, closed


def test_parse_int_valid():
    """Numeric text is converted to int"""
    assert AdvancedWindowLogic.parse_int(make_self(), "42", {}, "retry_attempts") == 42


def test_parse_int_invalid_keeps_previous():
    """Unparsable text keeps previous integer value from store"""
    store = {"retry_attempts": 7}
    assert AdvancedWindowLogic.parse_int(make_self(), "abc", store, "retry_attempts") == 7


def test_parse_int_invalid_without_previous_returns_zero():
    """Unparsable text without previous value falls back to 0"""
    assert AdvancedWindowLogic.parse_int(make_self(), None, {}, "table_timeout") == 0


def test_set_logging_level_maps_levels():
    """WARNING/WARN map to logging.WARNING, unknown falls back to DEBUG"""
    assert AdvancedWindowLogic.set_logging_level("WARNING") == logging.WARNING
    assert AdvancedWindowLogic.set_logging_level("WARN") == logging.WARNING
    assert AdvancedWindowLogic.set_logging_level("DEBUG") == logging.DEBUG
    assert AdvancedWindowLogic.set_logging_level("ERROR") == logging.ERROR
    assert AdvancedWindowLogic.set_logging_level("unknown") == 10


def test_ok_pressed_saves_values_and_closes():
    """OK writes combo/lineedit values into stores and closes the window"""
    constants = {
        "comparing_step": 1,
        "depth_report_check": 1,
        "retry_attempts": 1,
        "table_timeout": 1,
        "strings_amount": 1,
    }
    self_stub, closed = make_ok_self(constants)
    AdvancedWindowLogic.ok_pressed(self_stub)  # type: ignore[arg-type]
    assert constants == {
        "comparing_step": 5,
        "depth_report_check": 3,
        "retry_attempts": 2,
        "table_timeout": 10,
        "strings_amount": 100,
    }
    assert self_stub.system_config.logging_level == logging.DEBUG
    assert self_stub.system_config.path_to_logs == "/logs"
    assert self_stub.default_values.selected_schema_columns == ["a", "b", "c"]
    assert closed == [True]


def test_ok_pressed_keeps_previous_on_bad_number():
    """Unparsable numeric field keeps previous stored value"""
    constants = {"comparing_step": 42}
    self_stub, _closed = make_ok_self(constants, comparing_step="abc")
    AdvancedWindowLogic.ok_pressed(self_stub)  # type: ignore[arg-type]
    assert self_stub.default_values.constants.get("comparing_step") == 42


def test_cancel_pressed_closes_window():
    """Cancel just closes the window"""
    closed = []
    self_stub = SimpleNamespace(advanced_window=SimpleNamespace(close=lambda: closed.append(True)))
    AdvancedWindowLogic.cancel_pressed(self_stub)  # type: ignore[arg-type]
    assert closed == [True]


def test_set_default_value_sets_text_and_cursor():
    """Default value setter writes stringified value and resets cursor"""
    calls = []
    element = SimpleNamespace(
        setText=lambda value: calls.append(("text", value)),
        setCursorPosition=lambda position: calls.append(("cursor", position)),
    )
    AdvancedWindowLogic.set_default_value(element, 42)  # type: ignore[arg-type]
    assert calls == [("text", "42"), ("cursor", 0)]


def test_set_default_fills_widgets_with_defaults():
    """Reset fills all line edits from fresh defaults and selects combo index 4"""

    class IndexCombo:
        """Combo stub storing selected index"""

        index = 0

        def setCurrentIndex(self, index):
            """Stores the index"""
            self.index = index

    class StoreLineEdit:
        """Line edit stub storing its text"""

        def __init__(self):
            self.value = ""

        def setText(self, value):
            """Stores the text"""
            self.value = value

        def setCursorPosition(self, position):
            """Ignores cursor position"""

    line_edits = SimpleNamespace(
        comparing_step=StoreLineEdit(),
        depth_report_check=StoreLineEdit(),
        schema_columns=StoreLineEdit(),
        retry_attempts=StoreLineEdit(),
        table_timeout=StoreLineEdit(),
        strings_amount=StoreLineEdit(),
        path_to_logs=StoreLineEdit(),
    )
    combo = IndexCombo()
    self_stub = SimpleNamespace(
        main_ui=SimpleNamespace(line_edits=line_edits, combo_boxes=combo),
        system_config=SimpleNamespace(path_to_logs="/logs"),
    )
    self_stub.set_default_value = AdvancedWindowLogic.set_default_value
    AdvancedWindowLogic.set_default(self_stub)  # type: ignore[arg-type]
    fresh = DefaultValues()
    assert combo.index == 4
    assert line_edits.comparing_step.value == str(fresh.constants.get("comparing_step"))
    assert line_edits.schema_columns.value == ",".join(fresh.selected_schema_columns)
    assert line_edits.path_to_logs.value == "/logs"


def make_schema_self(monkeypatch, engine_value):
    """Returns self stub for get_schema_columns with faked helper and inspector"""
    columns = [{"name": "table_catalog"}, {"name": "table_schema"}]
    monkeypatch.setattr(
        "ui_logic.advanced_window_logic.inspect",
        lambda _engine: SimpleNamespace(get_columns=lambda _name, schema: columns),
    )
    monkeypatch.setattr(
        "ui_logic.advanced_window_logic.SqlAlchemyHelper",
        lambda _creds, _logger: SimpleNamespace(engine=engine_value),
    )
    credentials = SqlCredentials("h", 1, "u", "p", "b", "postgres")
    return (
        SimpleNamespace(
            logger=LOGGER,
            variables=SimpleNamespace(
                sql_variables=SimpleNamespace(prod=SimpleNamespace(credentials=credentials))
            ),
        ),
        columns,
    )


def test_get_schema_columns_reads_inspector(monkeypatch):
    """Column names come from information_schema inspection (U3)"""
    engine = create_engine("sqlite://")
    try:
        self_stub, columns = make_schema_self(monkeypatch, engine)
        assert AdvancedWindowLogic.get_schema_columns(self_stub) == [  # type: ignore[arg-type]
            column["name"] for column in columns
        ]
    finally:
        engine.dispose()


def test_get_schema_columns_without_engine_returns_empty(monkeypatch):
    """Missing engine yields empty column list"""
    self_stub, _columns = make_schema_self(monkeypatch, None)
    assert not AdvancedWindowLogic.get_schema_columns(self_stub)  # type: ignore[arg-type]
