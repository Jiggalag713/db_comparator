"""Unit tests for helpers.guards.LoggedSuppress (#148)"""

import logging

import pytest

from helpers.guards import LoggedSuppress

LOGGER = logging.getLogger("test_guards")


def test_no_error_reports_not_failed():
    """A clean block leaves error empty and failed() False"""
    guard = LoggedSuppress(LOGGER, "boom", ValueError)
    with guard:
        pass
    assert not guard.failed()
    assert guard.error_text() == ""


def test_suppressed_error_is_logged_and_recorded(caplog):
    """A raised ValueError is suppressed, logged with traceback and recorded"""
    guard = LoggedSuppress(LOGGER, "fetch failed", ValueError)
    with caplog.at_level(logging.ERROR, logger="test_guards"):
        with guard:
            raise ValueError("no such table")
    assert guard.failed()
    assert guard.error_text() == "ValueError: no such table"
    assert "fetch failed" in caplog.text
    assert "no such table" in caplog.text


def test_unlisted_exception_propagates():
    """An exception outside the guarded classes is not suppressed"""
    guard = LoggedSuppress(LOGGER, "boom", ValueError)
    with pytest.raises(KeyError), guard:
        raise KeyError("unexpected")
    assert not guard.failed()


def test_keyboard_interrupt_propagates():
    """BaseException subclasses stay unsuppressed even with Exception guard"""
    guard = LoggedSuppress(LOGGER, "boom", Exception)
    with pytest.raises(KeyboardInterrupt), guard:
        raise KeyboardInterrupt
    assert not guard.failed()
