"""Module contains implementation of comparing using dataframes"""

import re

import pandas as pd  # type: ignore
from sqlalchemy import text

IDENTIFIER_PATTERN = re.compile(r"^[A-Za-z0-9_$]+$")


def validate_identifier(name, kind) -> str:
    """Checks that given identifier is safe to use in SQL query, returns it as string"""
    if not IDENTIFIER_PATTERN.fullmatch(str(name)):
        raise ValueError(f"Unsafe {kind} name: {name!r}")
    return str(name)


def get_table_schema_dataframe(instance_type, table, engine, columns):
    """Returns dataframe red from sql.
    instance_type is the database name; MySQL stores it in table_schema,
    PostgreSQL in table_catalog with the table living in the 'public' schema."""
    validate_identifier(table, "table")
    columns_list = ",".join(validate_identifier(column, "column") for column in columns)
    dialect = getattr(getattr(engine, "dialect", None), "name", "")
    if dialect == "postgresql":
        query = text(
            f"select {columns_list} from information_schema.columns "
            "where table_catalog=:table_schema and table_schema='public' "
            "and table_name=:table_name;"
        )
    else:
        query = text(
            f"select {columns_list} from information_schema.columns "
            "where table_schema=:table_schema and table_name=:table_name;"
        )
    with engine.connect() as conn:
        dataframe = pd.read_sql(
            sql=query, con=conn, params={"table_schema": instance_type, "table_name": table}
        )
    return dataframe


def quote_char(engine) -> str:
    """Returns the identifier quote character for the engine's dialect"""
    dialect = getattr(getattr(engine, "dialect", None), "name", "")
    if dialect == "mysql":
        return "`"
    return '"'


def get_table_data_dataframe(table, engine, logger, excluded_columns=None):
    """Returns dataframe with all data red from proper table.
    Columns listed in excluded_columns ('table.column' or bare 'column')
    are dropped from the result before comparing."""
    if engine is None:
        logger.error("Engine is not created, data of table %s is not read...", table)
        return pd.DataFrame()
    validate_identifier(table, "table")
    quote = quote_char(engine)
    query = text(f"select * from {quote}{table}{quote}")
    with engine.connect() as conn:
        dataframe = pd.read_sql(sql=query, con=conn)
    if excluded_columns:
        drop = [column for column in excluded_columns if column in dataframe.columns]
        if drop:
            dataframe = dataframe.drop(columns=drop)
    return dataframe


def get_metadata_dataframe_diff(prod_instance, test_instance, table, columns, logger):
    """Method implements comparing of two tables schemas using dataframes"""
    prod_schema = get_table_schema_dataframe(
        prod_instance.credentials.base, table, prod_instance.engine, columns
    )
    test_schema = get_table_schema_dataframe(
        test_instance.credentials.base, table, test_instance.engine, columns
    )
    result = get_dataframes_diff(prod_schema, test_schema, logger)
    return result


def get_dataframes_diff(prod_df, test_df, logger):
    """Method implements symmetric diff of two dataframes rows.
    Returns rows, which are present only in one of the dataframes.
    Comparing is performed by full row match, row order does not matter.
    If column sets differ, rows are aligned by union of columns
    (missing values are filled with NaN) and take part in comparing as is."""
    if prod_df.columns.tolist() != test_df.columns.tolist():
        logger.warning(
            f"Column sets differ: prod - {prod_df.columns.tolist()}, "
            f"test - {test_df.columns.tolist()}"
        )
    result = pd.concat([prod_df, test_df]).drop_duplicates(keep=False)
    if not result.empty:
        logger.debug("Dataframes differ!")
    return result
