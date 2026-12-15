"""Module contains tests for configuration.system_config"""

import logging

from configuration.system_config import SystemConfig


def test_get_logger_does_not_duplicate_handlers(tmp_path, monkeypatch):
    """Repeated SystemConfig creation must not add handlers again"""
    monkeypatch.setenv("COMPARATOR_RESULTS_DIR", str(tmp_path))
    logger = logging.getLogger("db_comparator")
    initial_level = logger.level
    try:
        first = SystemConfig()
        count_after_first = len(first.logger.handlers)
        second = SystemConfig()
        assert second.logger is first.logger
        assert len(second.logger.handlers) == count_after_first
        assert count_after_first >= 2
    finally:
        logger.setLevel(initial_level)
