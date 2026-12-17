"""Module contains tests for ButtonsLogic pure functions"""

from ui_logic.buttons import ButtonsLogic, compose_status_message


def test_compose_status_message_prod_side_first():
    """Prod message goes first, empty current message yields single part"""
    assert compose_status_message("", "h:db", "connected", True) == "h:db connected"


def test_compose_status_message_test_side_second():
    """Test message is appended after existing prod part"""
    assert compose_status_message("h1:db1 connected", "h2:db2", "connected", False) == (
        "h1:db1 connected, h2:db2 connected"
    )


def test_compose_status_message_prod_update_keeps_test_state():
    """Prod-side update keeps the existing test-side state"""
    assert compose_status_message(
        "h1:db1 connected, h2:db2 connected", "h3:db3", "disconnected", True
    ) == ("h3:db3 disconnected, h2:db2 connected")


def test_compose_status_message_test_update_keeps_prod_state():
    """Test-side update keeps the existing prod-side state"""
    assert compose_status_message("h1:db1 connected", "h2:db2", "disconnected", False) == (
        "h1:db1 connected, h2:db2 disconnected"
    )


def test_compose_status_message_ignores_empty_parts():
    """Empty parts of the current message are dropped"""
    assert compose_status_message(", ", "h:db", "connected", False) == "h:db connected"


def test_is_prod():
    """prod maps to True, anything else to False"""
    assert ButtonsLogic.is_prod("prod") is True
    assert ButtonsLogic.is_prod("test") is False
