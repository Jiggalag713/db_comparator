"""Module contains tests for table_calculation"""

import logging
from types import SimpleNamespace

from pytest_helper import get_error_text
from ui_logic.table_calculation import TableCalculation

LOGGER = logging.getLogger("test_table_calculation")


def test_calculate_table_list_empty_side(table_calculation):
    """calculate_table_list returns tables.all when one side has no tables"""
    table_calc = table_calculation
    table_calc.sql_variables.prod.tables = {}
    table_calc.sql_variables.tables.all = {"first": ["one"]}
    assert table_calc.calculate_table_list() == {"first": ["one"]}


def test_get_common_tables(table_calculation):
    """get_common_tables"""
    actual = table_calculation.get_common_tables(
        table_calculation.sql_variables.prod.tables, table_calculation.sql_variables.test.tables
    )
    expected = {"second": ["one", "two"], "third": ["one", "two"]}
    assert actual == expected, get_error_text(actual, expected)


def test_get_common_tables_stores_missing(table_calculation):
    """Unique tables land in the missing['test'] / missing['prod'] stores (#101)"""
    table_calculation.get_common_tables(
        table_calculation.sql_variables.prod.tables, table_calculation.sql_variables.test.tables
    )
    tables = table_calculation.sql_variables.tables
    assert tables.missing["test"] == ["first"], get_error_text(tables.missing["test"], ["first"])
    assert tables.missing["prod"] == ["fourth"], get_error_text(tables.missing["prod"], ["fourth"])


def test_find_unique_tables(table_calculation, caplog):
    """find_unique_tables logs warning with unique tables and returns them sorted"""
    prod_tables = set(table_calculation.sql_variables.prod.tables)
    test_tables = set(table_calculation.sql_variables.test.tables)
    with caplog.at_level(logging.WARNING):
        returned = table_calculation.find_unique_tables(
            prod_tables, test_tables, table_calculation.sql_variables.prod
        )
    assert "first" in caplog.text, get_error_text(caplog.text, "first")
    assert returned == ["first"], get_error_text(returned, ["first"])


def test_calculate_includes_excludes(table_calculation):
    """calculate_includes_excludes fills included and hard_excluded tables"""
    table_calc = table_calculation
    table_calc.sql_variables.tables.all = table_calc.calculate_table_list()
    table_calc.calculate_includes_excludes()
    actual_included = table_calc.sql_variables.tables.included
    expected_included = {"second": ["one", "two"]}
    assert actual_included == expected_included, get_error_text(actual_included, expected_included)
    actual_hard_excluded = list(table_calc.sql_variables.tables.hard_excluded)
    assert actual_hard_excluded == ["third"], get_error_text(actual_hard_excluded, ["third"])


def test_unique_table_columns(table_calculation):
    """unique_table_columns returns message with unique columns or empty string"""
    credentials = table_calculation.sql_variables.prod.credentials
    actual = table_calculation.unique_table_columns("table", ["one", "two"], ["one"], credentials)
    assert "two" in actual, get_error_text(actual, "two")
    assert table_calculation.unique_table_columns("table", ["one"], ["one"], credentials) == ""


def test_get_reason():
    """get_reason joins non-empty reasons"""
    assert TableCalculation.get_reason("prod reason", "test reason") == "prod reason,test reason"
    assert TableCalculation.get_reason("", "test reason") == "test reason"
    assert TableCalculation.get_reason("prod reason", "") == "prod reason"
    assert TableCalculation.get_reason("", "") == ""


def test_calculate_excluded_columns(table_calculation):
    """calculate_excluded_columns adds columns of excluded tables"""
    table_calc = table_calculation
    table_calc.sql_variables.tables.all = {"second": ["one", "two"], "third": ["one", "two"]}
    table_calc.sql_variables.tables.excluded = {"second": ["1", "2"]}
    table_calc.sql_variables.columns.excluded = []
    table_calc.calculate_excluded_columns()
    actual = table_calc.sql_variables.columns.excluded
    expected = ["second.one", "second.two"]
    assert actual == expected, get_error_text(actual, expected)


def test_calculate_includes_excludes_respects_excluded(table_calculation):
    """Excluded tables are never auto-included, their columns go to excluded_columns"""
    table_calc = table_calculation
    table_calc.sql_variables.prod.tables = {"second": ["one", "two"], "third": ["one", "two"]}
    table_calc.sql_variables.test.tables = {"second": ["one", "two"], "third": ["one", "two"]}
    table_calc.sql_variables.tables.all = {"second": ["one", "two"], "third": ["one", "two"]}
    table_calc.sql_variables.tables.excluded = {"second": ["1", "2"]}
    table_calc.sql_variables.tables.included = {}
    table_calc.calculate_includes_excludes()
    assert table_calc.sql_variables.tables.included == {"third": ["one", "two"]}, get_error_text(
        table_calc.sql_variables.tables.included, {"third": ["one", "two"]}
    )
    assert "second.one" in table_calc.sql_variables.columns.excluded


def test_validate_included_tables_drops_unknown(caplog):
    """Config included tables missing from reflection are dropped, values normalized (E7)"""
    variables = make_custom_variables(
        tables_all={"first": ["one", "two"]},
        prod_tables={"first": ["one", "two"]},
        test_tables={"first": ["one", "two"]},
    )
    calc = TableCalculation(variables)
    variables.sql_variables.tables.included = {"first": ["stale"], "ghost": []}
    with caplog.at_level(logging.WARNING):
        calc.calculate_includes_excludes()
    tables = variables.sql_variables.tables
    assert tables.included == {"first": ["one", "two"]}
    assert any("ghost" in record.getMessage() for record in caplog.records)


def test_validate_included_tables_records_structure_drift():
    """Explicitly included tables with different structures stay in comparing
    by user request but are reported via structure_drift (#101)"""
    variables = make_custom_variables(
        tables_all={"drift": ["a", "b"]},
        prod_tables={"drift": ["a", "b"]},
        test_tables={"drift": ["a", "c"]},
    )
    calc = TableCalculation(variables)
    variables.sql_variables.tables.included = {"drift": ["a", "b"]}
    calc.calculate_includes_excludes()
    tables = variables.sql_variables.tables
    assert tables.included == {"drift": ["a", "b"]}, get_error_text(
        tables.included, {"drift": ["a", "b"]}
    )
    assert "drift" in tables.structure_drift
    assert "b" in tables.structure_drift["drift"]
    assert "c" in tables.structure_drift["drift"]


def test_validate_included_tables_no_drift_no_record():
    """Matching structures of explicitly included tables leave structure_drift empty"""
    variables = make_custom_variables(
        tables_all={"same": ["one", "two"]},
        prod_tables={"same": ["one", "two"]},
        test_tables={"same": ["one", "two"]},
    )
    calc = TableCalculation(variables)
    variables.sql_variables.tables.included = {"same": []}
    calc.calculate_includes_excludes()
    assert variables.sql_variables.tables.structure_drift == {}


def test_find_unique_tables_no_unique_no_warning(table_calculation, caplog):
    """No warning is logged and empty list returned when there are no unique tables"""
    tables = set(table_calculation.sql_variables.prod.tables)
    with caplog.at_level(logging.WARNING):
        returned = table_calculation.find_unique_tables(
            tables, set(tables), table_calculation.sql_variables.prod
        )
    assert not [record for record in caplog.records if record.levelno >= logging.WARNING]
    assert returned == []


def test_get_tables_dict(table_calculation):
    """get_tables_dict maps table list to prod columns"""
    actual = table_calculation.get_tables_dict(["first", "missing"])
    assert actual == {"first": ["one", "two"], "missing": None}


def make_custom_variables(tables_all, prod_tables, test_tables):
    """Builds variables mock with given table sets"""
    sql_variables = SimpleNamespace(
        prod=SimpleNamespace(
            tables=prod_tables, credentials=SimpleNamespace(host="host", base="prod")
        ),
        test=SimpleNamespace(
            tables=test_tables, credentials=SimpleNamespace(host="host", base="test")
        ),
        tables=SimpleNamespace(
            all=tables_all,
            included={},
            excluded={},
            hard_excluded={},
            structure_drift={},
            get_compare=lambda: [],
        ),
        columns=SimpleNamespace(excluded=[]),
    )
    return SimpleNamespace(sql_variables=sql_variables, logger=LOGGER)


def test_fulfill_include_tables_hard_excludes_different_columns():
    """Same-named table with different columns goes to hard_excluded, not included"""
    variables = make_custom_variables(
        tables_all={"same": ["one"], "diff": ["a", "b"]},
        prod_tables={"same": ["one"], "diff": ["a", "b"]},
        test_tables={"same": ["one"], "diff": ["a", "c"]},
    )
    calc = TableCalculation(variables)
    calc.fulfill_include_tables()
    tables = variables.sql_variables.tables
    assert tables.included == {"same": ["one"]}
    assert "diff" in tables.hard_excluded
    assert "b" in tables.hard_excluded["diff"]
    assert "c" in tables.hard_excluded["diff"]


def test_get_hard_excluded_reason_joins_both_sides():
    """Reason contains unique columns of both prod and test sides"""
    variables = make_custom_variables([], {}, {})
    calc = TableCalculation(variables)
    prod = SimpleNamespace(
        tables={"t": ["a", "b"]}, credentials=SimpleNamespace(host="h1", base="prod")
    )
    test = SimpleNamespace(
        tables={"t": ["a", "c"]}, credentials=SimpleNamespace(host="h2", base="test")
    )
    reason = calc.get_hard_excluded_reason("t", prod, test)
    assert "b" in reason and "c" in reason
