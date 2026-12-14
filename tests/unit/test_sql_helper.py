"""Module contains tests for sql_helper"""
import logging

from sqlalchemy.engine import Engine

from helpers.sql_helper import SqlAlchemyHelper, SqlCredentials

LOGGER = logging.getLogger('test_sql_helper')


def make_helper(credentials) -> SqlAlchemyHelper:
    """Creates SqlAlchemyHelper instance without calling __init__"""
    helper = SqlAlchemyHelper.__new__(SqlAlchemyHelper)
    helper.credentials = credentials
    helper.logger = LOGGER
    return helper


def test_get_engine_full():
    """get_engine builds engine with escaped credentials and database"""
    credentials = SqlCredentials(host='127.0.0.1', port='3306', user='user',
                                 password='p@ss/w:rd', base='test_db')
    engine = make_helper(credentials).get_engine()
    assert isinstance(engine, Engine)
    assert engine.url.host == '127.0.0.1'
    assert engine.url.port == 3306
    assert engine.url.database == 'test_db'
    assert engine.url.username == 'user'
    assert engine.url.password == 'p@ss/w:rd'


def test_get_engine_without_base():
    """get_engine builds engine without database"""
    credentials = SqlCredentials(host='127.0.0.1', port='3306', user='user',
                                 password='pass')
    engine = make_helper(credentials).get_engine()
    assert isinstance(engine, Engine)
    assert engine.url.database is None
    assert engine.url.host == '127.0.0.1'


def test_get_engine_none():
    """get_engine returns None when some parameter is missing"""
    credentials = SqlCredentials(host='127.0.0.1')
    assert make_helper(credentials).get_engine() is None
