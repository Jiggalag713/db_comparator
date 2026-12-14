"""Module contains implementation of comparing using dataframes"""
import pandas as pd  # type: ignore


def get_table_schema_dataframe(instance_type, table, engine, columns):
    """Returns dataframe red from sql"""
    query = f"select {','.join(columns)} from information_schema.columns " \
            f"where table_schema='{instance_type}' and " \
            f"table_name='{table}';"
    with engine.connect() as conn:
        dataframe = pd.read_sql(sql=query,
                         con=conn.connection)
    return dataframe


def get_table_data_dataframe(table, engine, logger):
    """Returns dataframe with all data red from proper table"""
    if engine is None:
        logger.error('Engine is not created, data of table %s is not read...', table)
        return pd.DataFrame()
    query = f'select * from `{table}`'
    with engine.connect() as conn:
        dataframe = pd.read_sql(sql=query, con=conn)
    return dataframe


def get_metadata_dataframe_diff(prod_instance, test_instance, table, columns, logger):
    """Method implements comparing of two tables schemas using dataframes"""
    prod_schema = get_table_schema_dataframe('prod', table, prod_instance.engine, columns)
    test_schema = get_table_schema_dataframe('test', table, test_instance.engine, columns)
    result = get_dataframes_diff(prod_schema, test_schema, logger)
    return result


def get_dataframes_diff(prod_df, test_df, logger):
    """Method implements symmetric diff of two dataframes rows.
    Returns rows, which are present only in one of the dataframes.
    Comparing is performed by full row match, row order does not matter.
    If column sets differ, rows are aligned by union of columns
    (missing values are filled with NaN) and take part in comparing as is."""
    if prod_df.columns.tolist() != test_df.columns.tolist():
        logger.warning(f'Column sets differ: prod - {prod_df.columns.tolist()}, '
                       f'test - {test_df.columns.tolist()}')
    result = pd.concat([prod_df, test_df]).drop_duplicates(keep=False)
    if not result.empty:
        logger.debug('Dataframes differ!')
    return result
