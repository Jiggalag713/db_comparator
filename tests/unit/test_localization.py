"""Module contains tests for the UI localization helpers (issue #142)"""

from configuration import localization


def setup_function(_function):
    """Every test starts from the default English language"""
    localization.set_language("en")


def test_tr_identity_in_english():
    """tr returns the same string in the default English mode"""
    localization.set_language("en")
    assert localization.tr("Included tables:") == "Included tables:"
    assert localization.tr("No such string in dictionary") == "No such string in dictionary"
    assert localization.tr("") == ""


def test_tr_translates_known_strings_in_russian():
    """tr maps exact English keys to Russian translations"""
    localization.set_language("ru")
    assert localization.tr("Included tables:") == "Включённые таблицы:"
    assert localization.tr("Clear all") == "Очистить всё"
    assert localization.tr("Compare schema") == "Сравнивать схему"
    assert localization.tr("Advanced settings") == "Дополнительные настройки"


def test_tr_unknown_string_degrades_to_english():
    """Unknown and dynamic strings stay unchanged in Russian mode"""
    localization.set_language("ru")
    assert localization.tr("Dynamic table: orders") == "Dynamic table: orders"
    assert localization.tr("") == ""


def test_set_language_invalid_falls_back_to_english():
    """Unsupported language codes fall back to English"""
    localization.set_language("de")
    assert localization.current_language() == "en"
    localization.set_language("")
    assert localization.current_language() == "en"
    localization.set_language(None)  # type: ignore[arg-type]
    assert localization.current_language() == "en"


def test_set_language_round_trip():
    """Language can be switched back and forth"""
    localization.set_language("ru")
    assert localization.current_language() == "ru"
    assert localization.tr("Workers:") == "Параллельные воркеры:"
    localization.set_language("en")
    assert localization.current_language() == "en"
    assert localization.tr("Workers:") == "Workers:"
