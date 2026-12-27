"""Module contains tests for the UI localization helpers (issue #142)"""

import ast
from pathlib import Path

from configuration import localization
from configuration.localization import _RU  # pylint: disable=no-name-in-module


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


def _fold_string(node):
    """Resolves a constant string, including + concatenation of constants;
    returns None for anything dynamic (f-strings, variables, calls) — such
    arguments degrade to English by design and are not checked"""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        left = _fold_string(node.left)
        right = _fold_string(node.right)
        if left is not None and right is not None:
            return left + right
    return None


def test_every_tr_literal_has_translation():
    """Guard: every constant string passed to tr() in product code must be a
    key of the translation table; catches missing keys and dead keys (#142)"""
    root = Path(__file__).resolve().parents[2]
    checked = 0
    for path in sorted(root.rglob("*.py")):
        if "tests" in path.parts or ".git" in path.parts:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            if not (isinstance(node.func, ast.Name) and node.func.id == "tr"):
                continue
            if len(node.args) != 1 or node.keywords:
                continue
            literal = _fold_string(node.args[0])
            if literal is None:
                continue
            assert literal in _RU, (
                f"{path.relative_to(root)}:{node.lineno}: tr() literal "
                f"{literal!r} is missing from localization._RU"
            )
            checked += 1
    assert checked > 40, "the guard should exercise a substantial number of call sites"
