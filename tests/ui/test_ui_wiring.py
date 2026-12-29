"""Tests of line-edit to store wiring (V4 regression guards) and UIElements toggle"""

from types import SimpleNamespace

import pytest

from PyQt5.QtWidgets import QComboBox, QLineEdit

from qt_support import SKIP_REASON, qapplication_supported

from configuration import localization
from configuration.advanced_ui_config import UIElements as AdvancedUIElements
from configuration.main_config import Configuration, ConfigurationLoader
from configuration.ui_config import UIElements
from configuration.variables import Variables
from helpers.helper import max_parallel_workers
from ui_elements.elements_position import CONNECTION_FIELDS

pytestmark = [
    pytest.mark.ui,
    pytest.mark.skipif(not qapplication_supported(), reason=SKIP_REASON),
    pytest.mark.usefixtures("qapp"),
]


def make_configuration(variables, included_tables=None, excluded_tables=None):
    """Returns Configuration instance without Qt UIElements constructor.
    When included/excluded widgets are passed, they are attached as a
    ui_elements stub, because product code (disable_exclude) reads them."""
    configuration = Configuration.__new__(Configuration)
    configuration.__dict__.update(
        {
            "variables": variables,
            "logger": variables.sql_variables.logger,
        }
    )
    if included_tables is not None and excluded_tables is not None:
        configuration.ui_elements = SimpleNamespace(  # type: ignore[assignment]
            line_edits=SimpleNamespace(
                included_tables=included_tables, excluded_tables=excluded_tables
            )
        )
    return configuration


def test_tables_typing_updates_stores(qtbot):
    """Typing into included/excluded/columns line edits updates the stores (V4).
    Excluded is typed into FIRST: once included is non-empty,
    disable_exclude disables the excluded widget and Qt drops its key events."""
    variables = Variables()
    included, excluded, columns = QLineEdit(), QLineEdit(), QLineEdit()
    configuration = make_configuration(variables, included, excluded)
    configuration.connect_other_line_edits(included, excluded, columns)
    qtbot.keyClicks(excluded, "third")
    qtbot.keyClicks(included, "first, second")
    qtbot.keyClicks(columns, "t.col, d.col")
    assert variables.sql_variables.tables.included == {"first": [], "second": []}
    assert variables.sql_variables.columns.excluded == ["t.col", "d.col"]
    assert variables.sql_variables.tables.excluded == {"third": []}


def test_included_typing_disables_excluded(qtbot):
    """Non-empty included list disables excluded line edit (V4)"""
    variables = Variables()
    included, excluded, columns = QLineEdit(), QLineEdit(), QLineEdit()
    configuration = make_configuration(variables, included, excluded)
    configuration.connect_other_line_edits(included, excluded, columns)
    qtbot.keyClicks(included, "first")
    assert not excluded.isEnabled()
    included.clear()
    assert excluded.isEnabled()


def test_sql_credentials_typing_updates_store(qtbot):
    """Typing into sql line edits updates credentials store"""
    widgets = SimpleNamespace(
        host=QLineEdit(),
        port=QLineEdit(),
        user=QLineEdit(),
        password=QLineEdit(),
        base=QLineEdit(),
        engine=QComboBox(),
    )
    credentials = SimpleNamespace()
    configuration = make_configuration(Variables())
    configuration.connect_sql_related_line_edits(widgets, credentials)
    qtbot.keyClicks(widgets.host, "myhost")
    qtbot.keyClicks(widgets.port, "3306")
    assert credentials.host == "myhost"
    assert credentials.port == "3306"


def test_sql_credentials_comma_joined_back_to_string(qtbot):
    """Comma-separated credential input is stored as a single string"""
    widgets = SimpleNamespace(
        host=QLineEdit(),
        port=QLineEdit(),
        user=QLineEdit(),
        password=QLineEdit(),
        base=QLineEdit(),
        engine=QComboBox(),
    )
    credentials = SimpleNamespace()
    configuration = make_configuration(Variables())
    configuration.connect_sql_related_line_edits(widgets, credentials)
    qtbot.keyClicks(widgets.host, "a,b")
    assert credentials.host == "a,b"
    assert not isinstance(credentials.host, list)


def test_engine_combobox_updates_credentials():
    """Choosing an engine in the combobox updates credentials (issue #109)"""
    widgets = SimpleNamespace(
        host=QLineEdit(),
        port=QLineEdit(),
        user=QLineEdit(),
        password=QLineEdit(),
        base=QLineEdit(),
        engine=QComboBox(),
    )
    widgets.engine.addItems(["mysql", "postgres", "sqlite"])
    credentials = SimpleNamespace(engine="mysql")
    configuration = make_configuration(Variables())
    configuration.connect_sql_related_line_edits(widgets, credentials)
    widgets.engine.setCurrentText("postgres")
    assert credentials.engine == "postgres"


def test_uielements_smoke_and_hidden_options():
    """UIElements constructs with default state; dead options (issue #103)
    are kept for config round-trip but stay out of the main grid; the schema
    family (issues #129, #141) sits in one highlighted group box on the grid"""
    elements = UIElements()
    check_schema = elements.checkboxes.get("check_schema")
    check_entities = elements.checkboxes.get("check_entities")
    check_reports = elements.checkboxes.get("check_reports")
    export_csv = elements.checkboxes.get("export_csv")
    assert check_schema is not None and check_entities is not None
    assert check_reports is not None and export_csv is not None
    assert check_schema.isChecked()
    for widget in (check_entities, check_reports, *elements.radio_buttons.values()):
        assert elements.positions.grid.indexOf(widget) == -1
    assert elements.positions.grid.indexOf(export_csv) != -1
    group = elements.positions.schema_group
    assert group is not None
    grid = elements.positions.grid
    assert grid.indexOf(group) != -1
    assert grid.getItemPosition(grid.indexOf(group)) == (6, 0, 3, 2)
    kind_boxes = tuple(
        elements.checkboxes.get(key)
        for key in (
            "check_schema",
            "check_indexes",
            "check_constraints",
            "check_triggers",
            "check_views",
        )
    )
    group_layout = group.layout()
    assert group_layout is not None
    for check_box in kind_boxes:
        assert check_box is not None
        assert check_box.isChecked()
        assert check_box.parent() is group
        assert group_layout.indexOf(check_box) != -1


def test_connection_inputs_grouped_by_side():
    """Connection labels and line edits live in per-side QGroupBoxes:
    Source (prod) at (0, 0), Target (test) at (0, 1) (issue #149)"""
    elements = UIElements()
    grid = elements.positions.grid
    for name, position in (("source_group", (0, 0, 1, 1)), ("target_group", (0, 1, 1, 1))):
        group = getattr(elements.positions, name)
        assert group is not None
        assert grid.indexOf(group) != -1
        assert grid.getItemPosition(grid.indexOf(group)) == position
    for group, line_edits in (
        (elements.positions.source_group, elements.line_edits.prod),
        (elements.positions.target_group, elements.line_edits.test),
    ):
        assert group is not None
        group_layout = group.layout()
        assert group_layout is not None
        for field in CONNECTION_FIELDS:
            edit = getattr(line_edits, field)
            assert edit.parent() is group
            assert group_layout.indexOf(edit) != -1


def test_schema_kinds_disabled_without_schema():
    """Unchecking Compare schema disables the dependent schema-kind boxes
    while preserving their checked state (issue #141)"""
    variables = Variables()
    configuration = make_configuration(variables)
    configuration.ui_elements = UIElements()  # type: ignore[assignment]
    configuration.set_check_boxes_variables()
    configuration.set_schema_kind_dependency()
    boxes = configuration.ui_elements.checkboxes
    boxes.get("check_schema").setChecked(False)
    for key in ("check_indexes", "check_constraints", "check_triggers", "check_views"):
        kind_box = boxes.get(key)
        assert not kind_box.isEnabled()
        assert kind_box.isChecked(), "disabled boxes keep their state"
    boxes.get("check_schema").setChecked(True)
    for key in ("check_indexes", "check_constraints", "check_triggers", "check_views"):
        assert boxes.get(key).isEnabled()
        assert boxes.get(key).isChecked()


def test_schema_kinds_start_disabled_from_config():
    """A config loaded with Compare schema off starts with the dependent
    schema-kind boxes disabled (issue #141)"""
    variables = Variables()
    variables.default_values.checks_customization["check_schema"] = False
    configuration = make_configuration(variables)
    configuration.ui_elements = UIElements()  # type: ignore[assignment]
    configuration.load_from_internal()
    boxes = configuration.ui_elements.checkboxes
    assert not boxes.get("check_schema").isChecked()
    for key in ("check_indexes", "check_constraints", "check_triggers", "check_views"):
        assert not boxes.get(key).isEnabled()


def test_check_box_toggles_update_store():
    """Toggling the schema-object checkboxes updates checks_customization
    through the shared wiring loop (issue #129)"""
    variables = Variables()
    configuration = make_configuration(variables)
    configuration.ui_elements = UIElements()  # type: ignore[assignment]
    configuration.set_check_boxes_variables()
    boxes = configuration.ui_elements.checkboxes
    checks = variables.default_values.checks_customization
    boxes.get("check_indexes").setChecked(False)
    boxes.get("check_views").setChecked(False)
    assert checks.get("check_indexes") is False
    assert checks.get("check_views") is False
    boxes.get("check_indexes").setChecked(True)
    assert checks.get("check_indexes") is True


def test_workers_combo_in_grid_and_wiring():
    """Workers combo sits on the main grid and updates the workers constant
    on selection (issue #130)"""
    variables = Variables()
    configuration = make_configuration(variables)
    configuration.ui_elements = UIElements()  # type: ignore[assignment]
    configuration.set_line_edit_variables()
    combo = configuration.ui_elements.line_edits.workers
    grid = configuration.ui_elements.positions.grid
    assert grid.indexOf(combo) != -1
    assert grid.getItemPosition(grid.indexOf(combo)) == (7, 3, 1, 1)
    assert combo.count() == max_parallel_workers()
    assert combo.itemText(0) == "1"
    combo.setCurrentIndex(2)
    assert variables.default_values.constants.get("workers") == 3


def test_workers_combo_loads_from_constants():
    """Saved constants select the matching combo item on config load
    (issue #130)"""
    variables = Variables()
    variables.default_values.constants["workers"] = 2
    configuration = make_configuration(variables)
    configuration.ui_elements = UIElements()  # type: ignore[assignment]
    ConfigurationLoader(configuration).load_another_line_edits()
    assert configuration.ui_elements.line_edits.workers.currentIndex() == 1


def test_advanced_window_hides_dead_fields():
    """Advanced window: dead constants (issue #103) are kept for config
    round-trip but stay out of the advanced grid; comparing_step and
    table_timeout returned with the key-based comparison (issue #107)"""
    advanced = AdvancedUIElements()
    line_edits = advanced.line_edits
    labels = advanced.labels
    grid = advanced.positions.grid
    hidden_edits = (
        "depth_report_check",
        "retry_attempts",
        "strings_amount",
        "path_to_logs",
    )
    hidden_labels = (
        labels.number_labels.get("depth_report_check_label"),
        labels.number_labels.get("retry_attempts_label"),
        labels.number_labels.get("strings_amount_label"),
        labels.text_labels.get("path_to_logs_label"),
    )
    for edit in hidden_edits:
        assert grid.indexOf(getattr(line_edits, edit)) == -1
    for label in hidden_labels:
        assert label is not None
        assert grid.indexOf(label) == -1
    for edit in ("comparing_step", "table_timeout", "schema_columns"):
        assert grid.indexOf(getattr(line_edits, edit)) != -1
    assert grid.indexOf(labels.text_labels.get("logging_level_label")) != -1


def test_retranslate_switches_texts():
    """Language switch translates labels, buttons, checkboxes, radios and
    tooltips; switching back restores English (issue #142)"""
    ui = UIElements()
    try:
        localization.set_language("ru")
        ui.labels.retranslate()
        ui.buttons.retranslate()
        ui.line_edits.retranslate()
        ui.retranslate()
        assert ui.labels.included_tables.text() == "Включённые таблицы:"
        assert ui.labels.prod.host.text() == "Хост источника"
        assert (
            ui.labels.prod.host.toolTip()
            == "Введите хост, где расположена база-источник.\nПример: db.example.com"
        )
        source_group = ui.positions.source_group
        assert source_group is not None
        assert source_group.title() == "Источник"
        target_group = ui.positions.target_group
        assert target_group is not None
        assert target_group.title() == "Цель"
        assert ui.buttons.btn_clear_all.text() == "Очистить всё"
        assert ui.buttons.btn_advanced.text() == "Дополнительно"
        check_schema = ui.checkboxes.get("check_schema")
        assert check_schema is not None
        assert check_schema.text() == "Сравнивать схему"
        detailed = ui.radio_buttons.get("detailed")
        assert detailed is not None
        assert detailed.text() == "Подробно"
        assert ui.labels.checking_mode.toolTip() == "Выберите тип проверки"
    finally:
        localization.set_language("en")
        ui.labels.retranslate()
        ui.buttons.retranslate()
        ui.line_edits.retranslate()
        ui.retranslate()
    assert ui.labels.included_tables.text() == "Included tables:"
    assert ui.buttons.btn_clear_all.text() == "Clear all"
    assert ui.labels.checking_mode.toolTip() == "Select type of checking"


def test_radio_slot_dispatches_on_key_not_text():
    """The report-type slot uses the radio dict key (the mode value), so it
    keeps working when widget texts are translated (issue #142 review)"""
    variables = Variables()
    configuration = make_configuration(variables)
    configuration.ui_elements = UIElements()  # type: ignore[assignment]
    radios = configuration.ui_elements.radio_buttons
    radios.get("day-sum").setChecked(True)
    configuration.get_radio_button_value()
    assert variables.default_values.mode == "day-sum"
    localization.set_language("ru")
    try:
        radios.get("day-sum").setText("Сводка за день")
        configuration.get_radio_button_value()
        assert variables.default_values.mode == "day-sum"
    finally:
        localization.set_language("en")


def test_advanced_ui_retranslate():
    """The advanced settings window supports retranslation after a language
    switch: it is a singleton created at startup (issue #142 review)"""
    advanced = AdvancedUIElements()
    localization.set_language("ru")
    try:
        advanced.retranslate()
        label = advanced.labels.text_labels.get("logging_level_label")
        assert label is not None
        assert label.text() == "Уровень логирования"
        btn_cancel = advanced.buttons.get("btn_cancel")
        assert btn_cancel is not None
        assert btn_cancel.text() == "Отмена"
        btn_reset = advanced.buttons.get("btn_reset")
        assert btn_reset is not None
        assert btn_reset.text() == "Настройки по умолчанию"
    finally:
        localization.set_language("en")
        advanced.retranslate()
    assert label.text() == "Logging level"
