"""Module contains class implemented serialization of application configuration"""

from typing import Dict

from configuration.default_variables import DefaultValues
from configuration.sql_variables import SqlVariables
from configuration.system_config import SystemConfig
from configuration.variables import Variables
from helpers.sql_helper import SqlAlchemyHelper, normalize_engine, validated_pg_schema


def save_configuration(variables: Variables) -> Dict:
    """Method implements serialization of current application configuration
    to file"""
    config = {}
    sql_variables: SqlVariables = variables.sql_variables
    for key in sql_variables.__dict__:
        if key in ["prod", "test"]:
            config.update(host_properties_to_json(key, sql_variables))
    for key in ["included", "excluded"]:
        value = sql_variables.tables.__dict__.get(key)
        if isinstance(value, dict):
            config.update(
                {key: {table: columns for table, columns in value.items() if table != ""}}
            )
    value = sql_variables.columns.__dict__.get("excluded")
    if isinstance(value, list):
        config.update({"excluded_columns": [column for column in value if column != ""]})
    config.update(variables_to_json(variables))
    config.update(serialize_check_customization_state(variables.default_values))
    return config


def serialize_check_customization_state(default_values: DefaultValues) -> Dict:
    """Method intended for state serialization of main window check_boxes"""
    checks = default_values.checks_customization
    return {
        "check_entities": checks.get("check_entities"),
        "check_reports": checks.get("check_reports"),
        "check_schema": checks.get("check_schema"),
        "fail_fast": checks.get("fail_fast"),
        "export_csv": checks.get("export_csv"),
        "check_indexes": checks.get("check_indexes"),
        "check_constraints": checks.get("check_constraints"),
        "check_triggers": checks.get("check_triggers"),
        "check_views": checks.get("check_views"),
        "report_check_type": default_values.mode,
    }


def host_properties_to_json(instance_type: str, instance: SqlVariables) -> Dict:
    """Method intended for serializing part of SqlAlchemyHelper instance
    to config file"""
    example = instance.__dict__.get(instance_type)
    if not isinstance(example, SqlAlchemyHelper):
        return {}
    return {
        f"{instance_type}.host": example.credentials.host,
        f"{instance_type}.port": example.credentials.port,
        f"{instance_type}.user": example.credentials.user,
        f"{instance_type}.password": example.credentials.password,
        f"{instance_type}.base": example.credentials.base,
        f"{instance_type}.engine": example.credentials.engine,
        f"{instance_type}.sslmode": example.credentials.options.sslmode,
        f"{instance_type}.sslrootcert": example.credentials.options.sslrootcert,
        f"{instance_type}.ssl_ca": example.credentials.options.ssl_ca,
        f"{instance_type}.connect_timeout": example.credentials.options.connect_timeout,
    }


def system_variables_to_json(system_config: SystemConfig) -> Dict:
    """Method intended to serialization system variables to config file.
    Machine-specific paths (log/service/result directories) are not serialized,
    they are derived from the current machine on load"""
    return {
        "logging_level": system_config.logging_level,
    }


def variables_to_json(variables: Variables) -> Dict:
    """Method intended to serialization of all other variables to config file"""
    system_config = variables.__dict__.get("system_config")
    if isinstance(system_config, SystemConfig):
        property_dict: Dict = system_variables_to_json(system_config)
        default_values = variables.default_values
        property_dict.update(
            {
                "comparing_step": default_values.constants.get("comparing_step"),
                "depth_report_check": default_values.constants.get("depth_report_check"),
                "retry_attempts": default_values.constants.get("retry_attempts"),
                "strings_amount": default_values.constants.get("strings_amount"),
                "table_timeout": default_values.constants.get("table_timeout"),
                "workers": default_values.constants.get("workers"),
                "csv_max_rows": default_values.constants.get("csv_max_rows"),
                "pg_schema": default_values.constants.get("pg_schema"),
                "schema_columns": default_values.schema.selected,
                "keys": default_values.stores.keys,
                "watermarks": default_values.stores.watermarks,
                "checksums": default_values.stores.checksums,
                "language": default_values.language,
                "report_template": default_values.report.template,
            }
        )
        return property_dict
    return {}


CHECK_BOX_KEYS = frozenset(
    {
        "check_schema",
        "fail_fast",
        "check_reports",
        "check_entities",
        "export_csv",
        "check_indexes",
        "check_constraints",
        "check_triggers",
        "check_views",
    }
)
CONSTANT_KEYS = frozenset(
    {
        "comparing_step",
        "depth_report_check",
        "retry_attempts",
        "strings_amount",
        "table_timeout",
        "workers",
        "csv_max_rows",
        "pg_schema",
    }
)
TABLE_KEYS = frozenset({"included", "excluded", "included_tables", "excluded_tables"})
SINGLE_VALUE_KEYS = frozenset(
    {
        "logging_level",
        "excluded_columns",
        "keys",
        "watermarks",
        "checksums",
        "language",
        "report_template",
        "report_check_type",
    }
)
INSTANCE_TYPES = frozenset({"prod", "test"})
CREDENTIAL_FIELDS = frozenset(
    {
        "host",
        "port",
        "user",
        "password",
        "base",
        "engine",
        "sslmode",
        "sslrootcert",
        "ssl_ca",
        "connect_timeout",
    }
)
# Optional-connection keys (issue #127) live in the nested ConnectionOptions
# bundle instead of the flat SqlCredentials fields.
CREDENTIAL_OPTION_FIELDS = frozenset({"sslmode", "sslrootcert", "ssl_ca", "connect_timeout"})


def is_credential_key(key: str) -> bool:
    """Returns True for keys of the 'prod.host' form targeting SqlCredentials"""
    instance_type, _, field = key.partition(".")
    return instance_type in INSTANCE_TYPES and field in CREDENTIAL_FIELDS


def apply_credential_value(sql_variables, key, value) -> None:
    """Writes a 'prod.host'-style key into the credentials of the named instance"""
    instance_type, _, field = key.partition(".")
    instance = sql_variables.__dict__.get(instance_type)
    if not isinstance(instance, SqlAlchemyHelper):
        return
    if field == "engine" and isinstance(value, str):
        value = normalize_engine(value) or value
    target = instance.credentials
    if field in CREDENTIAL_OPTION_FIELDS:
        target = target.options
    target.__dict__.update({field: value})


def apply_logging_level(variables, value) -> None:
    """Applies logging level to system config and to the logger itself"""
    variables.system_config.logging_level = value
    variables.logger.setLevel(value)


def mirror_pg_schema(variables, value) -> None:
    """Mirrors the shared pg_schema constant onto both sides' credentials
    so reflection and data queries use it (#135); invalid or empty values
    store '' which keeps the default 'public' behavior"""
    schema = validated_pg_schema(value, variables.logger)
    for instance in (variables.sql_variables.prod, variables.sql_variables.test):
        instance.credentials.options.schema = schema


def apply_default_value(variables, key, value) -> None:
    """Applies keys that only write into default_values or system config"""
    default_values = variables.default_values
    if key in CHECK_BOX_KEYS:
        default_values.checks_customization.update({key: value})
    elif key in CONSTANT_KEYS:
        default_values.constants.update({key: value})
        if key == "pg_schema":
            mirror_pg_schema(variables, value)
    elif key == "logging_level":
        apply_logging_level(variables, value)
    elif key == "schema_columns":
        default_values.schema.selected = value
    elif key == "keys" and isinstance(value, dict):
        default_values.stores.keys = value
    elif key == "watermarks" and isinstance(value, dict):
        default_values.stores.watermarks = value
    elif key == "checksums" and isinstance(value, dict):
        default_values.stores.checksums = value
    elif key == "language" and value in ("en", "ru"):
        default_values.language = value
    elif key == "report_template" and isinstance(value, str):
        default_values.report.template = value
    elif key == "report_check_type":
        default_values.mode = value


def known_config_key(key: str) -> bool:
    """Returns True for every top-level config key the application
    understands (issue #133)"""
    return (
        key in CHECK_BOX_KEYS
        or key in CONSTANT_KEYS
        or key in TABLE_KEYS
        or key in SINGLE_VALUE_KEYS
        or key == "schema_columns"
        or is_credential_key(key)
    )


def unknown_config_keys(config: Dict) -> list:
    """Returns the sorted top-level config keys that are not recognized;
    unknown keys are ignored on load (issue #133)"""
    return sorted(key for key in config if not known_config_key(key))


def deserialize_config(variables, config: Dict) -> list:
    """Loads variables from config to UI variables. Returns the list of
    unknown top-level keys; they are ignored and warned about (issue #133)"""
    sql_variables = variables.sql_variables
    unknown = unknown_config_keys(config)
    if unknown:
        variables.logger.warning("Unknown configuration keys are ignored: %s", ", ".join(unknown))
    for key, value in config.items():
        if value is None:
            continue
        if is_credential_key(key):
            apply_credential_value(sql_variables, key, value)
        elif key in TABLE_KEYS:
            proc_tables_key(sql_variables.tables, key, value)
        elif key == "excluded_columns" and isinstance(value, list):
            sql_variables.columns.__dict__.update({"excluded": value})
        else:
            apply_default_value(variables, key, value)
    return unknown


TABLES_ATTR = {
    "included": "included",
    "included_tables": "included",
    "excluded": "excluded",
    "excluded_tables": "excluded",
}


def tables_attr(key: str) -> str:
    """Maps a config key to the Tables attribute it fills"""
    return TABLES_ATTR[key]


def proc_tables_key(tables, key, value) -> None:
    """Fills tables.included / tables.excluded from config value.
    Supports both current dict format ({'table': ['column1', ...]}) and
    legacy list format (['table1', 'table2'])."""
    if isinstance(value, dict):
        tables.__dict__.update({tables_attr(key): value})
    elif isinstance(value, list):
        tables.__dict__.update({tables_attr(key): {name: [] for name in value}})
