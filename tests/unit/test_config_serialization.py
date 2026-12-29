"""Module contains tests for config_serialization"""

import logging
from pathlib import Path
from types import SimpleNamespace

from pytest_helper import customization_checks, get_error_text, result_dict
from ui_logic import config_serialization


def test_default_save_configuration(default_variables):
    """test_default_save_configuration"""
    actual = config_serialization.save_configuration(default_variables)
    expected = result_dict(default_variables)
    assert actual == expected, get_error_text(actual, expected)


def test_save_configuration(variables):
    """test_save_configuration"""
    actual = config_serialization.save_configuration(variables)
    expected = result_dict(variables)
    assert actual == expected, get_error_text(actual, expected)


def test_serialize_check_customization_state(variables):
    """test_serialize_check_customization_state"""
    actual = config_serialization.serialize_check_customization_state(variables.default_values)
    expected = customization_checks(variables)
    assert actual == expected, get_error_text(actual, expected)


def test_prod_host_properties_to_json(variables):
    """test_prod_host_properties_to_json"""
    actual = config_serialization.host_properties_to_json("prod", variables.sql_variables)
    raw = result_dict(variables)
    expected = {
        "prod.host": raw.get("prod.host"),
        "prod.port": raw.get("prod.port"),
        "prod.user": raw.get("prod.user"),
        "prod.password": raw.get("prod.password"),
        "prod.base": raw.get("prod.base"),
        "prod.engine": raw.get("prod.engine"),
        "prod.sslmode": raw.get("prod.sslmode"),
        "prod.sslrootcert": raw.get("prod.sslrootcert"),
        "prod.ssl_ca": raw.get("prod.ssl_ca"),
        "prod.connect_timeout": raw.get("prod.connect_timeout"),
    }
    assert actual == expected, get_error_text(actual, expected)


def test_test_host_properties_to_json(variables):
    """test_test_host_properties_to_json"""
    actual = config_serialization.host_properties_to_json("test", variables.sql_variables)
    raw = result_dict(variables)
    expected = {
        "test.host": raw.get("test.host"),
        "test.port": raw.get("test.port"),
        "test.user": raw.get("test.user"),
        "test.password": raw.get("test.password"),
        "test.base": raw.get("test.base"),
        "test.engine": raw.get("test.engine"),
        "test.sslmode": raw.get("test.sslmode"),
        "test.sslrootcert": raw.get("test.sslrootcert"),
        "test.ssl_ca": raw.get("test.ssl_ca"),
        "test.connect_timeout": raw.get("test.connect_timeout"),
    }
    assert actual == expected, get_error_text(actual, expected)


def test_system_variables_to_json(variables):
    """test_system_variables_to_json: machine paths are not serialized"""
    actual = config_serialization.system_variables_to_json(variables.system_config)
    assert actual == {"logging_level": variables.system_config.logging_level}


def test_variables_to_json(variables):
    """test_variables_to_json"""
    actual = config_serialization.variables_to_json(variables)
    raw = result_dict(variables)
    expected = config_serialization.system_variables_to_json(variables.system_config)
    expected.update(
        {
            "comparing_step": raw.get("comparing_step"),
            "depth_report_check": raw.get("depth_report_check"),
            "retry_attempts": raw.get("retry_attempts"),
            "strings_amount": raw.get("strings_amount"),
            "table_timeout": raw.get("table_timeout"),
            "workers": raw.get("workers"),
            "csv_max_rows": raw.get("csv_max_rows"),
            "pg_schema": raw.get("pg_schema"),
            "schema_columns": raw.get("schema_columns"),
            "keys": raw.get("keys"),
            "watermarks": raw.get("watermarks"),
            "checksums": raw.get("checksums"),
            "language": raw.get("language"),
            "report_template": raw.get("report_template"),
        }
    )
    assert actual == expected, get_error_text(actual, expected)


def test_deserialize_config(variables, fresh_variables):
    """Config saved from a filled instance must fully restore into a fresh one"""
    saved = config_serialization.save_configuration(variables)
    config_serialization.deserialize_config(fresh_variables, saved)
    actual = config_serialization.save_configuration(fresh_variables)
    assert actual == saved, get_error_text(actual, saved)


def test_deserialize_restores_falsy_values(fresh_variables):
    """False checkboxes and empty dicts/lists must survive save→deserialize→save"""
    fresh_variables.default_values.checks_customization.update(
        {
            "check_schema": False,
            "fail_fast": False,
            "check_reports": False,
            "check_entities": False,
            "check_indexes": False,
            "check_constraints": False,
            "check_triggers": False,
            "check_views": False,
        }
    )
    fresh_variables.sql_variables.tables.included = {}
    fresh_variables.sql_variables.tables.excluded = {}
    fresh_variables.sql_variables.columns.excluded = []
    saved = config_serialization.save_configuration(fresh_variables)
    restored = fresh_variables.__class__()
    config_serialization.deserialize_config(restored, saved)
    actual = config_serialization.save_configuration(restored)
    assert actual == saved, get_error_text(actual, saved)
    assert restored.default_values.checks_customization.get("check_schema") is False
    assert restored.default_values.checks_customization.get("fail_fast") is False
    assert restored.default_values.checks_customization.get("check_reports") is False
    assert restored.default_values.checks_customization.get("check_entities") is False
    for key in ("check_indexes", "check_constraints", "check_triggers", "check_views"):
        assert restored.default_values.checks_customization.get(key) is False


def test_schema_object_keys_default_on_legacy_config(fresh_variables):
    """Configs saved before #129 lack the schema-object toggles; the
    defaults (all enabled) must survive deserialization untouched"""
    config_serialization.deserialize_config(
        fresh_variables,
        {"check_schema": True, "fail_fast": False, "export_csv": False},
    )
    checks = fresh_variables.default_values.checks_customization
    for key in ("check_indexes", "check_constraints", "check_triggers", "check_views"):
        assert checks.get(key) is True


def test_deserialize_legacy_list_format(fresh_variables):
    """Legacy list format for included/excluded tables is restored as dicts"""
    config_serialization.deserialize_config(
        fresh_variables, {"included_tables": ["a", "b"], "excluded_tables": ["c"]}
    )
    assert fresh_variables.sql_variables.tables.included == {"a": [], "b": []}
    assert fresh_variables.sql_variables.tables.excluded == {"c": []}


def test_deserialize_legacy_dict_format(fresh_variables):
    """Legacy dict format under *_tables keys restores proper attributes"""
    config_serialization.deserialize_config(
        fresh_variables, {"included_tables": {"a": ["col"]}, "excluded_tables": {"c": []}}
    )
    assert fresh_variables.sql_variables.tables.included == {"a": ["col"]}
    assert fresh_variables.sql_variables.tables.excluded == {"c": []}


def test_keys_round_trip(fresh_variables):
    """keys dict survives save→deserialize→save; non-dict values are ignored (#107)"""
    fresh_variables.default_values.stores.keys = {"orders": ["order_id"], "default": ["id"]}
    saved = config_serialization.save_configuration(fresh_variables)
    restored = fresh_variables.__class__()
    config_serialization.deserialize_config(restored, saved)
    assert restored.default_values.stores.keys == {"orders": ["order_id"], "default": ["id"]}
    config_serialization.deserialize_config(restored, {"keys": "nope"})
    assert restored.default_values.stores.keys == {"orders": ["order_id"], "default": ["id"]}


def test_tls_credentials_round_trip(fresh_variables):
    """TLS options survive save→deserialize→save on both instances (#127)"""
    fresh_variables.sql_variables.prod.credentials.options.sslmode = "require"
    fresh_variables.sql_variables.prod.credentials.options.sslrootcert = "C:/ca/prod.pem"
    fresh_variables.sql_variables.prod.credentials.options.connect_timeout = 10
    fresh_variables.sql_variables.test.credentials.options.ssl_ca = "C:/ca/test.pem"
    saved = config_serialization.save_configuration(fresh_variables)
    restored = fresh_variables.__class__()
    config_serialization.deserialize_config(restored, saved)
    actual = config_serialization.save_configuration(restored)
    assert actual == saved, get_error_text(actual, saved)
    assert restored.sql_variables.prod.credentials.options.sslmode == "require"
    assert restored.sql_variables.prod.credentials.options.sslrootcert == "C:/ca/prod.pem"
    assert restored.sql_variables.prod.credentials.options.connect_timeout == 10
    assert restored.sql_variables.test.credentials.options.ssl_ca == "C:/ca/test.pem"


def test_report_template_round_trip(fresh_variables):
    """report_template path survives save→deserialize→save; non-str values are ignored (#111)"""
    fresh_variables.default_values.report.template = "C:/templates/report.html"
    saved = config_serialization.save_configuration(fresh_variables)
    restored = fresh_variables.__class__()
    config_serialization.deserialize_config(restored, saved)
    actual = config_serialization.save_configuration(restored)
    assert actual == saved, get_error_text(actual, saved)
    assert restored.default_values.report.template == "C:/templates/report.html"
    config_serialization.deserialize_config(restored, {"report_template": 123})
    assert restored.default_values.report.template == "C:/templates/report.html"


def test_deserialize_report_check_type(fresh_variables):
    """Saved report_check_type key restores default_values.mode"""
    config_serialization.deserialize_config(fresh_variables, {"report_check_type": "day-sum"})
    assert fresh_variables.default_values.mode == "day-sum"


def test_engine_alias_normalized(fresh_variables):
    """'PostgreSQL' engine value from config is normalized to 'postgres' (U10)"""
    config_serialization.deserialize_config(fresh_variables, {"prod.engine": "PostgreSQL"})
    assert fresh_variables.sql_variables.prod.credentials.engine == "postgres"


def test_host_properties_to_json_non_helper(fresh_variables):
    """Non-SqlAlchemyHelper instance produces empty dict"""
    fresh_variables.sql_variables.prod = SimpleNamespace()
    actual = config_serialization.host_properties_to_json("prod", fresh_variables.sql_variables)
    assert not actual


def test_language_round_trip(fresh_variables):
    """language key survives save→deserialize→save (#142)"""
    fresh_variables.default_values.language = "ru"
    saved = config_serialization.save_configuration(fresh_variables)
    restored = fresh_variables.__class__()
    config_serialization.deserialize_config(restored, saved)
    actual = config_serialization.save_configuration(restored)
    assert actual == saved, get_error_text(actual, saved)
    assert restored.default_values.language == "ru"


def test_language_defaults_on_legacy_config(fresh_variables):
    """Configs saved before #142 lack the language key; default 'en' survives"""
    config_serialization.deserialize_config(fresh_variables, {})
    assert fresh_variables.default_values.language == "en"
    assert config_serialization.deserialize_config(fresh_variables, {}) == []


def test_language_invalid_value_ignored(fresh_variables):
    """Unsupported language values are ignored, default 'en' stays (#142)"""
    config_serialization.deserialize_config(fresh_variables, {"language": "de"})
    assert fresh_variables.default_values.language == "en"


def test_pg_schema_mirrored_to_both_sides(fresh_variables):
    """The shared pg_schema constant lands on both prod and test credentials (#135)"""
    config_serialization.deserialize_config(fresh_variables, {"pg_schema": "analytics"})
    assert fresh_variables.default_values.constants.get("pg_schema") == "analytics"
    assert fresh_variables.sql_variables.prod.credentials.options.schema == "analytics"
    assert fresh_variables.sql_variables.test.credentials.options.schema == "analytics"


def test_pg_schema_invalid_falls_back_to_public(fresh_variables):
    """An invalid pg_schema is not mirrored; both sides keep the public default (#135)"""
    config_serialization.deserialize_config(fresh_variables, {"pg_schema": "1bad"})
    assert fresh_variables.sql_variables.prod.credentials.options.schema == ""
    assert fresh_variables.sql_variables.test.credentials.options.schema == ""


def test_unknown_keys_reported_and_logged(fresh_variables, caplog):
    """Typo'd top-level keys are ignored, returned and warned about (#133)"""
    with caplog.at_level(logging.WARNING):
        unknown = config_serialization.deserialize_config(
            fresh_variables, {"check_schema": True, "comparing_stepp": 5, "prodf.host": "x"}
        )
    assert unknown == ["comparing_stepp", "prodf.host"]
    assert any("Unknown configuration keys are ignored" in message for message in caplog.messages)
    assert "comparing_stepp" in caplog.text
    # known keys are not reported
    assert "check_schema" not in unknown
    assert fresh_variables.default_values.checks_customization.get("check_schema") is True


def test_schema_columns_extra_is_unknown_and_not_applied(fresh_variables):
    """Only the exact schema_columns key is recognized; look-alikes are
    reported as unknown and must not overwrite the stored columns (#133)"""
    fresh_variables.default_values.schema.selected = ["COLUMN_NAME"]
    unknown = config_serialization.deserialize_config(
        fresh_variables, {"schema_columns_extra": ["X"]}
    )
    assert unknown == ["schema_columns_extra"]
    assert fresh_variables.default_values.schema.selected == ["COLUMN_NAME"]


def test_config_of_only_unknown_keys_applies_nothing(fresh_variables):
    """A config with no recognized keys reports them and applies nothing (#133)"""
    before = config_serialization.save_configuration(fresh_variables)
    unknown = config_serialization.deserialize_config(fresh_variables, {"unknown_only": 1})
    assert unknown == ["unknown_only"]
    assert config_serialization.save_configuration(fresh_variables) == before


def test_every_known_key_family_is_recognized(fresh_variables):
    """A config using every documented key family produces no unknown keys (#133)"""
    config = {
        "check_schema": True,
        "export_csv": False,
        "workers": 2,
        "csv_max_rows": 10,
        "logging_level": "INFO",
        "schema_columns": ["COLUMN_NAME"],
        "keys": {"default": ["id"]},
        "watermarks": {"default": "id"},
        "checksums": {"default": True},
        "language": "en",
        "report_template": "r.html",
        "report_check_type": "detailed",
        "included_tables": {"a": []},
        "excluded_tables": {"b": []},
        "excluded_columns": ["c.col"],
        "prod.host": "h1",
        "test.port": 5432,
        # legacy constants (#103) and TLS keys must be recognized too
        "depth_report_check": 7,
        "retry_attempts": 5,
        "strings_amount": 1000,
        "prod.sslmode": "require",
        "test.connect_timeout": 10,
    }
    assert config_serialization.deserialize_config(fresh_variables, config) == []
    assert fresh_variables.sql_variables.prod.credentials.host == "h1"


def test_readme_config_reference_covers_keys():
    """The README Configuration reference section names every known key (#133)"""
    readme = Path(__file__).resolve().parents[2] / "README.md"
    text = readme.read_text(encoding="utf-8")
    marker = "### Configuration reference"
    assert marker in text, "README must contain a Configuration reference section"
    section = text.split(marker, 1)[1].split("\n### ", 1)[0]
    for key in (
        "prod.host",
        "prod.port",
        "prod.user",
        "prod.base",
        "prod.engine",
        "prod.sslmode",
        "prod.sslrootcert",
        "prod.ssl_ca",
        "test.connect_timeout",
        "included",
        "excluded",
        "included_tables",
        "excluded_tables",
        "excluded_columns",
        "check_schema",
        "fail_fast",
        "check_reports",
        "check_entities",
        "export_csv",
        "check_indexes",
        "check_constraints",
        "check_triggers",
        "check_views",
        "report_check_type",
        "comparing_step",
        "table_timeout",
        "workers",
        "csv_max_rows",
        "pg_schema",
        "schema_columns",
        "keys",
        "watermarks",
        "checksums",
        "language",
        "report_template",
        "logging_level",
    ):
        assert key in section, f"README Configuration reference misses {key}"
