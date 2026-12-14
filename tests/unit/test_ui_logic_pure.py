"""Tests for UI-layer logic that does not require Qt widgets"""
from configuration.variables import Variables
from ui_logic.buttons import compose_status_message
from ui_logic.line_edits import LineEditsLogic


class TestComposeStatusMessage:
    """Tests of status bar message composing"""

    def test_prod_side_first_connect(self):
        """Prod message goes first, existing test state is kept"""
        message = compose_status_message('Prod disconnected, test disconnected',
                                         'host:db', 'connected', True)
        assert message == 'host:db connected, test disconnected'

    def test_prod_side_keeps_test_state(self):
        """Existing test state is preserved after prod update"""
        message = compose_status_message('prod:db connected, test:db connected',
                                         'other:db', 'connected', True)
        assert message == 'other:db connected, test:db connected'

    def test_test_side_appends_after_prod(self):
        """Test message is appended after existing prod state"""
        message = compose_status_message('host:db connected',
                                         'other:db', 'disconnected', False)
        assert message == 'host:db connected, other:db disconnected'

    def test_message_without_comma(self):
        """Unparsed message without comma does not crash composing"""
        message = compose_status_message('some single message',
                                         'host:db', 'connected', True)
        assert message == 'host:db connected'


class TestGetAllColumns:
    """Tests of excluded columns list building"""

    def make_logic(self):
        """Returns LineEditsLogic with prepared tables state"""
        logic = LineEditsLogic(Variables())
        logic.sql_variables.tables.all = {'first': ['one', 'two'],
                                          'second': ['three']}
        return logic

    def test_included_has_priority(self):
        """Columns are taken from included tables when it is not empty"""
        logic = self.make_logic()
        logic.sql_variables.tables.included = {'second': ['three']}
        assert logic.get_all_columns() == ['second.three']

    def test_excluded_tables_are_skipped(self):
        """When included is empty, excluded tables are dropped from all"""
        logic = self.make_logic()
        logic.sql_variables.tables.included = {}
        logic.sql_variables.tables.excluded = {'first': []}
        assert logic.get_all_columns() == ['second.three']

    def test_columns_sorted_and_qualified(self):
        """Columns are qualified with table name and sorted"""
        logic = self.make_logic()
        logic.sql_variables.tables.included = {'b': ['x'], 'a': ['z']}
        assert logic.get_all_columns() == ['a.z', 'b.x']


def test_set_db_empty_list_returns_empty_string():
    """set_db returns empty string when databases list is empty"""
    assert LineEditsLogic.set_db([], 'any_db') == ''
