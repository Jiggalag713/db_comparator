"""Module contains tests for configuration.main_config value setters"""
from types import SimpleNamespace

from configuration.main_config import Configuration, set_tables_value, set_value


class FakeWidget:
    """Mimics QLineEdit.text() interface"""

    def __init__(self, text):
        self._text = text

    def text(self):
        return self._text


def test_transform_text_comma_separated():
    """Comma-separated text becomes list of stripped non-empty parts"""
    assert Configuration.transform_text(FakeWidget('a, b,,c')) == ['a', 'b', 'c']


def test_transform_text_plain_stays_string():
    """Text without commas stays a string"""
    assert Configuration.transform_text(FakeWidget('plain')) == 'plain'


def test_transform_text_only_commas():
    """Text consisting of only commas/empty parts becomes empty list"""
    assert Configuration.transform_text(FakeWidget(',, ')) == []


def test_set_value_list():
    """list type stores normalized list of strings, single value becomes list"""
    store = {}
    set_value(FakeWidget('b, a'), store, 'excluded', list)
    assert store == {'excluded': ['b', 'a']}
    set_value(FakeWidget('solo'), store, 'columns', list)
    assert store == {'excluded': ['b', 'a'], 'columns': ['solo']}


def test_set_value_str():
    """str type stores plain string"""
    store = {}
    set_value(FakeWidget('C:\\logs'), store, 'path', str)
    assert store == {'path': 'C:\\logs'}


def test_set_value_int():
    """int type stores converted int"""
    store = {}
    set_value(FakeWidget('42'), store, 'comparing_step', int)
    assert store == {'comparing_step': 42}


def test_set_value_int_invalid_keeps_previous():
    """Unparsable int leaves previous value untouched"""
    store = {'comparing_step': 7}
    set_value(FakeWidget('abc'), store, 'comparing_step', int)
    assert store == {'comparing_step': 7}


def test_set_tables_value():
    """Comma-separated widget text fills tables dict with empty column lists"""
    tables = SimpleNamespace()
    set_tables_value(FakeWidget('a, b'), tables, 'included')
    assert tables.included == {'a': [], 'b': []}


def test_set_tables_value_replaces_previous():
    """New value fully replaces previous dict"""
    tables = SimpleNamespace(included={'old': []})
    set_tables_value(FakeWidget('new'), tables, 'included')
    assert tables.included == {'new': []}


def test_set_tables_value_empty_clears():
    """Empty widget text clears the dict"""
    tables = SimpleNamespace(excluded={'old': []})
    set_tables_value(FakeWidget(''), tables, 'excluded')
    assert tables.excluded == {}
