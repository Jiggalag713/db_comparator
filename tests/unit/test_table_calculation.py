"""Module contains tests for table_calculation"""
import logging

from pytest_helper import get_error_text
from ui_logic.table_calculation import TableCalculation

LOGGER = logging.getLogger('test_table_calculation')


def test_calculate_table_list_empty_side(table_calculation):
    """calculate_table_list returns tables.all when one side has no tables"""
    table_calc = table_calculation
    table_calc.sql_variables.prod.tables = {}
    table_calc.sql_variables.tables.all = {'first': ['one']}
    assert table_calc.calculate_table_list() == {'first': ['one']}


def test_get_common_tables(table_calculation):
    """get_common_tables"""
    actual = table_calculation.get_common_tables(table_calculation.sql_variables.prod.tables,
                                                 table_calculation.sql_variables.test.tables)
    expected = {
        'second': ['one', 'two'],
        'third': ['one', 'two']
    }
    assert actual == expected, get_error_text(actual, expected)


def test_find_unique_tables(table_calculation, caplog):
    """find_unique_tables logs warning with unique tables"""
    prod_tables = set(table_calculation.sql_variables.prod.tables)
    test_tables = set(table_calculation.sql_variables.test.tables)
    with caplog.at_level(logging.WARNING):
        table_calculation.find_unique_tables(prod_tables, test_tables,
                                             table_calculation.sql_variables.prod)
    assert 'first' in caplog.text, get_error_text(caplog.text, 'first')


def test_calculate_includes_excludes(table_calculation):
    """calculate_includes_excludes fills included and hard_excluded tables"""
    table_calc = table_calculation
    table_calc.sql_variables.tables.all = table_calc.calculate_table_list()
    table_calc.calculate_includes_excludes()
    actual_included = table_calc.sql_variables.tables.included
    expected_included = {'second': ['one', 'two']}
    assert actual_included == expected_included, get_error_text(actual_included,
                                                                expected_included)
    actual_hard_excluded = list(table_calc.sql_variables.tables.hard_excluded)
    assert actual_hard_excluded == ['third'], get_error_text(actual_hard_excluded, ['third'])


def test_unique_table_columns(table_calculation):
    """unique_table_columns returns message with unique columns or empty string"""
    credentials = table_calculation.sql_variables.prod.credentials
    actual = table_calculation.unique_table_columns('table', ['one', 'two'], ['one'],
                                                    credentials)
    assert 'two' in actual, get_error_text(actual, 'two')
    assert table_calculation.unique_table_columns('table', ['one'], ['one'],
                                                  credentials) == ''


def test_get_reason():
    """get_reason joins non-empty reasons"""
    assert TableCalculation.get_reason('prod reason', 'test reason') == \
           'prod reason,test reason'
    assert TableCalculation.get_reason('', 'test reason') == 'test reason'
    assert TableCalculation.get_reason('prod reason', '') == 'prod reason'
    assert TableCalculation.get_reason('', '') == ''


def test_calculate_excluded_columns(table_calculation):
    """calculate_excluded_columns adds columns of excluded tables"""
    table_calc = table_calculation
    table_calc.sql_variables.tables.all = {'second': ['one', 'two'],
                                           'third': ['one', 'two']}
    table_calc.sql_variables.tables.excluded = {'second': ['1', '2']}
    table_calc.sql_variables.columns.excluded = []
    table_calc.calculate_excluded_columns()
    actual = table_calc.sql_variables.columns.excluded
    expected = ['second.one', 'second.two']
    assert actual == expected, get_error_text(actual, expected)


def test_calculate_includes_excludes_respects_excluded(table_calculation):
    """Excluded tables are never auto-included, their columns go to excluded_columns"""
    table_calc = table_calculation
    table_calc.sql_variables.prod.tables = {'second': ['one', 'two'],
                                            'third': ['one', 'two']}
    table_calc.sql_variables.test.tables = {'second': ['one', 'two'],
                                            'third': ['one', 'two']}
    table_calc.sql_variables.tables.all = {'second': ['one', 'two'],
                                           'third': ['one', 'two']}
    table_calc.sql_variables.tables.excluded = {'second': ['1', '2']}
    table_calc.sql_variables.tables.included = {}
    table_calc.calculate_includes_excludes()
    assert table_calc.sql_variables.tables.included == {'third': ['one', 'two']}, \
        get_error_text(table_calc.sql_variables.tables.included,
                       {'third': ['one', 'two']})
    assert 'second.one' in table_calc.sql_variables.columns.excluded


def test_find_unique_tables_no_unique_no_warning(table_calculation, caplog):
    """No warning is logged when there are no unique tables"""
    tables = set(table_calculation.sql_variables.prod.tables)
    with caplog.at_level(logging.WARNING):
        table_calculation.find_unique_tables(tables, set(tables),
                                             table_calculation.sql_variables.prod)
    assert not [record for record in caplog.records
                if record.levelno >= logging.WARNING]


def test_get_tables_dict(table_calculation):
    """get_tables_dict maps table list to prod columns"""
    actual = table_calculation.get_tables_dict(['first', 'missing'])
    assert actual == {'first': ['one', 'two'], 'missing': None}
