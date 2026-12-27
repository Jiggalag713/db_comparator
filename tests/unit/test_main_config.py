"""Module contains tests for configuration.main_config value setters"""

from types import SimpleNamespace

from configuration.main_config import Configuration, set_tables_value, set_value


class FakeWidget:  # pylint: disable=too-few-public-methods
    """Mimics QLineEdit.text() interface"""

    def __init__(self, text):
        """Stores text to return from .text()"""
        self._text = text

    def text(self):
        """Returns stored text"""
        return self._text


def test_transform_text_comma_separated():
    """Comma-separated text becomes list of stripped non-empty parts"""
    assert Configuration.transform_text(FakeWidget("a, b,,c")) == ["a", "b", "c"]


def test_transform_text_plain_stays_string():
    """Text without commas stays a string"""
    assert Configuration.transform_text(FakeWidget("plain")) == "plain"


def test_transform_text_only_commas():
    """Text consisting of only commas/empty parts becomes empty list"""
    assert Configuration.transform_text(FakeWidget(",, ")) == []


def test_set_value_list():
    """list type stores normalized list of strings, single value becomes list"""
    store: dict = {}
    set_value(FakeWidget("b, a"), store, "excluded", list)
    assert store == {"excluded": ["b", "a"]}
    set_value(FakeWidget("solo"), store, "columns", list)
    assert store == {"excluded": ["b", "a"], "columns": ["solo"]}


def test_set_value_str():
    """str type stores plain string"""
    store: dict = {}
    set_value(FakeWidget("C:\\logs"), store, "path", str)
    assert store == {"path": "C:\\logs"}


def test_set_value_int():
    """int type stores converted int"""
    store: dict = {}
    set_value(FakeWidget("42"), store, "comparing_step", int)
    assert store == {"comparing_step": 42}


def test_set_value_int_invalid_keeps_previous():
    """Unparsable int leaves previous value untouched"""
    store = {"comparing_step": 7}
    set_value(FakeWidget("abc"), store, "comparing_step", int)
    assert store == {"comparing_step": 7}


def test_set_tables_value():
    """Comma-separated widget text fills tables dict with empty column lists"""
    tables = SimpleNamespace()
    set_tables_value(FakeWidget("a, b"), tables, "included")
    assert tables.included == {"a": [], "b": []}


def test_set_tables_value_replaces_previous():
    """New value fully replaces previous dict"""
    tables = SimpleNamespace(included={"old": []})
    set_tables_value(FakeWidget("new"), tables, "included")
    assert tables.included == {"new": []}


def test_set_tables_value_empty_clears():
    """Empty widget text clears the dict"""
    tables = SimpleNamespace(excluded={"old": []})
    set_tables_value(FakeWidget(""), tables, "excluded")
    assert tables.excluded == {}


def test_set_tables_value_keeps_reflected_columns():
    """Column values come from tables.all so textChanged does not wipe them (U1)"""
    tables = SimpleNamespace(all={"a": ["one", "two"]}, included={})
    set_tables_value(FakeWidget("a, b"), tables, "included")
    assert tables.included == {"a": ["one", "two"], "b": []}


def make_configuration():
    """Builds Configuration without Qt UIElements"""
    return Configuration.__new__(Configuration)


def test_set_sql_related_value_joins_list():
    """Comma-separated credential becomes joined plain string"""
    config = make_configuration()
    credentials = SimpleNamespace()
    instance = SimpleNamespace(host=FakeWidget("a, b"))
    config.set_sql_related_value(instance, credentials, "host")
    assert credentials.host == "a,b"


def test_set_sql_related_value_plain_string():
    """Plain credential stays a string"""
    config = make_configuration()
    credentials = SimpleNamespace()
    instance = SimpleNamespace(port=FakeWidget("3306"))
    config.set_sql_related_value(instance, credentials, "port")
    assert credentials.port == "3306"


def test_set_sql_related_value_password_not_split():
    """Password keeps commas: stored as stripped plain string, never a list (U15)"""
    config = make_configuration()
    credentials = SimpleNamespace()
    instance = SimpleNamespace(password=FakeWidget("  p@ss,w:rd  "))
    config.set_sql_related_value(instance, credentials, "password")
    assert credentials.password == "p@ss,w:rd"


class FakeCheckBox:  # pylint: disable=too-few-public-methods,invalid-name
    """Mimics QCheckBox.isChecked() interface"""

    def __init__(self, checked):
        """Stores checked state"""
        self._checked = checked

    def isChecked(self):
        """Returns stored checked state"""
        return self._checked


def test_set_check_box_value():
    """Checkbox state is stored by key"""
    store: dict = {}
    Configuration.set_check_box_value(FakeCheckBox(True), store, "check_schema")
    Configuration.set_check_box_value(FakeCheckBox(False), store, "fail_fast")
    assert store == {"check_schema": True, "fail_fast": False}


def make_config_with_line_edits(included_text):
    """Builds Configuration with fake included/excluded line edits"""
    excluded_states: list = []
    excluded = SimpleNamespace(text=lambda: "", setEnabled=excluded_states.append)
    config = make_configuration()
    config.ui_elements = SimpleNamespace(
        line_edits=SimpleNamespace(
            included_tables=FakeWidget(included_text), excluded_tables=excluded
        )
    )
    return config, excluded_states


def test_disable_exclude_disables_when_included_filled():
    """excluded_tables is disabled while included_tables is not empty"""
    config, states = make_config_with_line_edits("a, b")
    config.disable_exclude()
    assert states == [False]


def test_disable_exclude_enables_when_included_empty():
    """excluded_tables is enabled again when included_tables is cleared"""
    config, states = make_config_with_line_edits("")
    config.disable_exclude()
    assert states == [True]


def test_load_another_line_edits_joins_excluded_with_hard_excluded():
    """Excluded line edit shows both excluded and hard_excluded tables"""
    config = make_configuration()
    written: dict = {}
    line_edits = SimpleNamespace(
        included_tables=SimpleNamespace(setText=lambda t: written.__setitem__("included", t)),
        excluded_tables=SimpleNamespace(setText=lambda t: written.__setitem__("excluded", t)),
        excluded_columns=SimpleNamespace(setText=lambda t: written.__setitem__("columns", t)),
        workers=SimpleNamespace(
            setCurrentIndex=lambda i: written.__setitem__("workers", i), count=lambda: 3
        ),
    )
    config.ui_elements = SimpleNamespace(line_edits=line_edits)
    config.variables = SimpleNamespace(
        sql_variables=SimpleNamespace(
            tables=SimpleNamespace(
                included={"t1": []}, excluded={"t2": []}, hard_excluded={"t3": []}
            ),
            columns=SimpleNamespace(excluded=["t2.col"]),
        ),
        default_values=SimpleNamespace(constants={"workers": 1}),
    )
    config.load_another_line_edits()
    assert written == {"included": "t1", "excluded": "t2,t3", "columns": "t2.col", "workers": 0}
