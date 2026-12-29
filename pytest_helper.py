"""Module intended for storing useful test functions"""


def get_error_text(actual, expected):
    """Constructs error message, displayed in case of assertion error"""
    return f"AR is {actual} " f"ER is {expected}"


def result_dict(variables):
    """Returns result dictionary for tests"""
    default_values = variables.default_values
    system_values = variables.system_config
    sql_variables = variables.sql_variables
    return {
        "check_entities": default_values.checks_customization.get("check_entities"),
        "check_reports": default_values.checks_customization.get("check_reports"),
        "check_schema": default_values.checks_customization.get("check_schema"),
        "check_indexes": default_values.checks_customization.get("check_indexes"),
        "check_constraints": default_values.checks_customization.get("check_constraints"),
        "check_triggers": default_values.checks_customization.get("check_triggers"),
        "check_views": default_values.checks_customization.get("check_views"),
        "export_csv": default_values.checks_customization.get("export_csv"),
        "comparing_step": default_values.constants.get("comparing_step"),
        "depth_report_check": default_values.constants.get("depth_report_check"),
        "excluded_columns": sql_variables.columns.excluded,
        "excluded": sql_variables.tables.excluded,
        "fail_fast": default_values.checks_customization.get("fail_fast"),
        "included": sql_variables.tables.included,
        "keys": default_values.stores.keys,
        "watermarks": default_values.stores.watermarks,
        "checksums": default_values.stores.checksums,
        "language": default_values.language,
        "report_template": default_values.report.template,
        "logging_level": system_values.logging_level,
        "prod.base": sql_variables.prod.credentials.base,
        "prod.engine": sql_variables.prod.credentials.engine,
        "prod.host": sql_variables.prod.credentials.host,
        "prod.port": sql_variables.prod.credentials.port,
        "prod.password": sql_variables.prod.credentials.password,
        "prod.user": sql_variables.prod.credentials.user,
        "prod.sslmode": sql_variables.prod.credentials.options.sslmode,
        "prod.sslrootcert": sql_variables.prod.credentials.options.sslrootcert,
        "prod.ssl_ca": sql_variables.prod.credentials.options.ssl_ca,
        "prod.connect_timeout": sql_variables.prod.credentials.options.connect_timeout,
        "report_check_type": default_values.mode,
        "retry_attempts": default_values.constants.get("retry_attempts"),
        "schema_columns": default_values.schema.selected,
        "strings_amount": default_values.constants.get("strings_amount"),
        "table_timeout": default_values.constants.get("table_timeout"),
        "workers": default_values.constants.get("workers"),
        "csv_max_rows": default_values.constants.get("csv_max_rows"),
        "pg_schema": default_values.constants.get("pg_schema"),
        "test.base": sql_variables.test.credentials.base,
        "test.engine": sql_variables.test.credentials.engine,
        "test.host": sql_variables.test.credentials.host,
        "test.port": sql_variables.test.credentials.port,
        "test.password": sql_variables.test.credentials.password,
        "test.user": sql_variables.test.credentials.user,
        "test.sslmode": sql_variables.test.credentials.options.sslmode,
        "test.sslrootcert": sql_variables.test.credentials.options.sslrootcert,
        "test.ssl_ca": sql_variables.test.credentials.options.ssl_ca,
        "test.connect_timeout": sql_variables.test.credentials.options.connect_timeout,
    }


def customization_checks(variables):
    """Returns dictionary of customization checks"""
    raw = result_dict(variables)
    return {
        "check_entities": raw.get("check_entities"),
        "check_reports": raw.get("check_reports"),
        "check_schema": raw.get("check_schema"),
        "fail_fast": raw.get("fail_fast"),
        "export_csv": raw.get("export_csv"),
        "check_indexes": raw.get("check_indexes"),
        "check_constraints": raw.get("check_constraints"),
        "check_triggers": raw.get("check_triggers"),
        "check_views": raw.get("check_views"),
        "report_check_type": raw.get("report_check_type"),
    }
