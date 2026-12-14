"""Module contains tests for advanced settings window pure logic"""
import logging
from types import SimpleNamespace

from ui_logic.advanced_window_logic import AdvancedWindowLogic

LOGGER = logging.getLogger('test_advanced_window_logic')


def make_self():
    """Returns minimal self stub for unbound method calls"""
    return SimpleNamespace(logger=LOGGER)


def test_parse_int_valid():
    """Numeric text is converted to int"""
    assert AdvancedWindowLogic.parse_int(make_self(), '42', {}, 'retry_attempts') == 42


def test_parse_int_invalid_keeps_previous():
    """Unparsable text keeps previous integer value from store"""
    store = {'retry_attempts': 7}
    assert AdvancedWindowLogic.parse_int(make_self(), 'abc', store,
                                         'retry_attempts') == 7


def test_parse_int_invalid_without_previous_returns_zero():
    """Unparsable text without previous value falls back to 0"""
    assert AdvancedWindowLogic.parse_int(make_self(), None, {}, 'table_timeout') == 0


def test_set_logging_level_maps_levels():
    """WARNING/WARN map to logging.WARNING, unknown falls back to DEBUG"""
    assert AdvancedWindowLogic.set_logging_level('WARNING') == logging.WARNING
    assert AdvancedWindowLogic.set_logging_level('WARN') == logging.WARNING
    assert AdvancedWindowLogic.set_logging_level('DEBUG') == logging.DEBUG
    assert AdvancedWindowLogic.set_logging_level('ERROR') == logging.ERROR
    assert AdvancedWindowLogic.set_logging_level('unknown') == 10
