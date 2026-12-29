"""Module intended for storing Configuration class"""

from dataclasses import dataclass, field

from PyQt5.QtWidgets import QCheckBox, QComboBox, QRadioButton, QLineEdit, QLabel

from configuration.ui_config import UIElements
from configuration.variables import Variables
from helpers.sql_helper import SqlAlchemyHelper


@dataclass
class Configuration:
    """Class intended to make together some different variables
    in purposes throwing of this to different methods"""

    variables: Variables
    ui_elements: UIElements = field(init=False, repr=True)

    def __post_init__(self):
        self.ui_elements = UIElements()
        self.logger = self.variables.logger
        self.set_connects()

    def set_connects(self):
        """Set connection between ui variables and internal logic variables"""
        self.set_line_edit_variables()
        self.set_check_boxes_variables()
        self.set_radio_buttons_variables()
        self.set_schema_kind_dependency()

    def set_schema_kind_dependency(self) -> None:
        """Connects the schema-kind check boxes to the Compare schema state.

        The schema comparison is the hierarchical parent of the schema-object
        toggles, so they are disabled while it is unchecked (issue #141)."""
        check_boxes = self.ui_elements.checkboxes
        schema_box = check_boxes.get("check_schema")
        if not isinstance(schema_box, QCheckBox):
            return
        schema_box.stateChanged.connect(lambda _state: self.apply_schema_kind_dependency())
        self.apply_schema_kind_dependency()

    def apply_schema_kind_dependency(self) -> None:
        """Syncs the enabled state of the schema-kind check boxes.

        The checked state of the disabled boxes is preserved, so re-enabling
        Compare schema restores them as they were."""
        check_boxes = self.ui_elements.checkboxes
        schema_box = check_boxes.get("check_schema")
        if not isinstance(schema_box, QCheckBox):
            return
        for key in ("check_indexes", "check_constraints", "check_triggers", "check_views"):
            kind_box = check_boxes.get(key)
            if isinstance(kind_box, QCheckBox):
                kind_box.setEnabled(schema_box.isChecked())

    def set_line_edit_variables(self) -> None:
        """Connects line_edits with appropriate variables in
        sql_variables/default_variables object"""
        line_edits = self.ui_elements.line_edits
        self.connect_sql_related_line_edits(
            line_edits.prod, self.variables.sql_variables.prod.credentials
        )
        self.connect_sql_related_line_edits(
            line_edits.test, self.variables.sql_variables.test.credentials
        )
        self.connect_other_line_edits(
            line_edits.included_tables, line_edits.excluded_tables, line_edits.excluded_columns
        )
        line_edits.workers.currentTextChanged.connect(
            lambda text: self.variables.default_values.constants.update({"workers": int(text)})
        )

    def connect_sql_related_line_edits(self, instance, credentials) -> None:
        """Connects sql-related line_edits with appropriate internal classes attributes"""
        instance.host.textChanged.connect(
            lambda: self.set_sql_related_value(instance, credentials, "host")
        )
        instance.port.textChanged.connect(
            lambda: self.set_sql_related_value(instance, credentials, "port")
        )
        instance.user.textChanged.connect(
            lambda: self.set_sql_related_value(instance, credentials, "user")
        )
        instance.password.textChanged.connect(
            lambda: self.set_sql_related_value(instance, credentials, "password")
        )
        instance.base.textChanged.connect(
            lambda: self.set_sql_related_value(instance, credentials, "base")
        )
        instance.engine.currentTextChanged.connect(
            lambda: self.set_sql_related_value(instance, credentials, "engine")
        )

    def connect_other_line_edits(self, included_tables, excluded_tables, excluded_columns) -> None:
        """Connects another line_edits with appropriate internal classes attributes"""
        tables = self.variables.sql_variables.tables
        columns = self.variables.sql_variables.columns
        included_tables.textChanged.connect(
            lambda: set_tables_value(included_tables, tables, "included")
        )
        included_tables.textChanged.connect(self.disable_exclude)
        excluded_tables.textChanged.connect(
            lambda: set_tables_value(excluded_tables, tables, "excluded")
        )
        excluded_columns.textChanged.connect(
            lambda: set_value(excluded_columns, columns.__dict__, "excluded", list)
        )

    def set_sql_related_value(self, instance, credentials, item) -> None:
        """Sets sql related value. Credentials are always stored as plain strings"""
        widget = instance.__dict__.get(item)
        if item == "password" and hasattr(widget, "text"):
            # Commas are legal password characters — never list-transform them (U15)
            value = widget.text().strip()
        elif item == "engine":
            value = widget.currentText() if widget is not None else ""
        else:
            value = self.transform_text(widget)
            if isinstance(value, list):
                value = ",".join(str(part) for part in value)
        credentials.__dict__.update({item: value})

    @staticmethod
    def transform_text(widget):
        """Transforms text from widget to appropriate form:
        comma-separated text becomes list of stripped non-empty parts"""
        text = widget.text()
        if "," in text:
            return [part.strip() for part in text.split(",") if part.strip()]
        return text

    def set_check_boxes_variables(self) -> None:
        """Connects check_boxes with appropriate variables in
        SQL_variables/default_variables object"""
        check_boxes = self.ui_elements.checkboxes
        store = self.variables.default_values.checks_customization
        keys = (
            "check_schema",
            "check_reports",
            "fail_fast",
            "check_entities",
            "export_csv",
            "check_indexes",
            "check_constraints",
            "check_triggers",
            "check_views",
        )
        for key in keys:
            check_box = check_boxes.get(key)
            if isinstance(check_box, QCheckBox):
                check_box.stateChanged.connect(
                    lambda _state=False, box=check_box, name=key: self.set_check_box_value(
                        box, store, name
                    )
                )

    @staticmethod
    def set_check_box_value(widget, fields, key) -> None:
        """Sets checkbox value from ui to appropriate variable"""
        fields.update({key: widget.isChecked()})

    def set_radio_buttons_variables(self) -> None:
        """Connects radio_buttons with appropriate variables in
        SQL_variables/default_variables object"""
        radio_buttons = self.ui_elements.radio_buttons
        day_sum = radio_buttons.get("day-sum")
        if isinstance(day_sum, QRadioButton):
            day_sum.clicked.connect(self.get_radio_button_value)
            self.logger.debug("day-sum radio_button successfully connected with mode")
        section_sum = radio_buttons.get("section-sum")
        if isinstance(section_sum, QRadioButton):
            section_sum.clicked.connect(self.get_radio_button_value)
            self.logger.debug("section-sum radio_button successfully connected with mode")
        detailed = radio_buttons.get("detailed")
        if isinstance(detailed, QRadioButton):
            detailed.clicked.connect(self.get_radio_button_value)
            self.logger.debug("detailed radio_button successfully connected with mode")

    def get_radio_button_value(self) -> None:
        """Connects radio_buttons with internal variables"""
        radio_buttons = self.ui_elements.radio_buttons
        # Dispatch on the dict key (which is the mode value), never on the
        # widget text: the text is translated in the Russian UI (issue #142).
        for key, widget in radio_buttons.items():
            if isinstance(widget, QRadioButton) and widget.isChecked():
                self.variables.default_values.mode = key

    def load_from_internal(self):
        """Loads values from internal objects to ui elements"""
        ConfigurationLoader(self).load_from_internal()

    def disable_exclude(self) -> None:
        """Disables excluded_table in case of included_tables is not empty"""
        if self.ui_elements.line_edits.included_tables.text():
            self.ui_elements.line_edits.excluded_tables.setEnabled(False)
        else:
            self.ui_elements.line_edits.excluded_tables.setEnabled(True)


class ConfigurationLoader:
    """Loads stored values into the main window UI widgets (issue #148).

    Split from Configuration to keep both classes within the public-method
    limit; reads only the shared variables/ui_elements/logger objects."""

    def __init__(self, configuration: Configuration):
        self.configuration = configuration
        self.variables = configuration.variables
        self.ui_elements = configuration.ui_elements

    @property
    def logger(self):
        """Read late: tests may replace configuration attributes after init"""
        return self.configuration.logger

    def load_from_internal(self):
        """Loads values from internal objects to ui elements"""
        self.load_line_edits()
        self.load_check_boxes()
        self.load_radio_buttons()
        # A config may load with Compare schema off — the dependent
        # schema-kind boxes must start disabled (issue #141).
        self.configuration.apply_schema_kind_dependency()

    def load_line_edits(self):
        """Loads values from internal objects to line edits"""
        self.load_sql_line_edits("prod")
        self.load_sql_line_edits("test")
        self.load_another_line_edits()

    def load_sql_line_edits(self, instance_type):
        """Loads values from internal objects to sql-related ui line edits"""
        instance = self.variables.sql_variables.__dict__.get(instance_type)
        if isinstance(instance, SqlAlchemyHelper):
            creds = instance.credentials
            instance_line_edits = self.ui_elements.line_edits.__dict__.get(instance_type)
            instance_labels = self.ui_elements.labels.__dict__.get(instance_type)
            for key in instance_line_edits.__dict__.keys():
                line_edit = instance_line_edits.__dict__.get(key)
                line_edit_value = creds.__dict__.get(key)
                if isinstance(line_edit, QComboBox):
                    self.load_engine_combobox(line_edit, line_edit_value, creds)
                elif isinstance(line_edit, QLineEdit):
                    self.load_credential_line_edit(key, line_edit, line_edit_value, instance_labels)
        else:
            self.logger.error("Instance type error. ER: SqlAlchemyHelper, AR: %s", type(instance))

    @staticmethod
    def load_engine_combobox(combobox: QComboBox, line_edit_value, credentials) -> None:
        """Selects the configured engine in a combobox, mysql when unknown.

        Credentials follow the combobox value even when the index did not
        change (no currentTextChanged fires), so an unknown configured
        engine is overwritten with the mysql fallback in both places."""
        index = combobox.findText(str(line_edit_value or "mysql"))
        combobox.setCurrentIndex(index if index >= 0 else 0)
        credentials.engine = combobox.currentText()

    @staticmethod
    def load_credential_line_edit(key, line_edit: QLineEdit, line_edit_value, label) -> None:
        """Fills one credential line edit and toggles base visibility"""
        line_edit.setText(str(line_edit_value) if line_edit_value is not None else "")
        if "base" in key and isinstance(label, QLabel):
            if line_edit_value:
                line_edit.show()
                label.show()
            else:
                line_edit.hide()
                label.hide()

    def load_another_line_edits(self):
        """Loads values from internal objects to ui line edits"""
        included_tables = self.variables.sql_variables.tables.included
        self.ui_elements.line_edits.included_tables.setText(",".join(included_tables))
        excluded_tables = self.variables.sql_variables.tables.excluded
        common_excluded_tables = excluded_tables.copy()
        hard_excluded = self.variables.sql_variables.tables.hard_excluded
        common_excluded_tables.update(hard_excluded)
        self.ui_elements.line_edits.excluded_tables.setText(",".join(common_excluded_tables))
        excluded_columns = self.variables.sql_variables.columns.excluded
        self.ui_elements.line_edits.excluded_columns.setText(",".join(excluded_columns))
        workers_combo = self.ui_elements.line_edits.workers
        raw_workers = self.variables.default_values.constants.get("workers")
        try:
            clamped = max(1, min(int(raw_workers or 1), workers_combo.count()))
        except (TypeError, ValueError):
            clamped = 1
        workers_combo.setCurrentIndex(clamped - 1)

    def load_check_boxes(self):
        """Loads checkboxes state from internal object"""
        check_boxes = self.ui_elements.checkboxes
        store = self.variables.default_values.checks_customization
        for key in check_boxes.keys():
            check_box = check_boxes.get(key)
            if isinstance(check_box, QCheckBox):
                cb_value = store.get(key)
                if isinstance(cb_value, bool):
                    check_box.setChecked(cb_value)
                else:
                    self.logger.debug(
                        "Incorrect type of checkbox value for cb %s", check_box.text()
                    )
                    self.logger.debug("ER: bool, AR: %s", type(cb_value))

    def load_radio_buttons(self):
        """Loads checkboxes state from internal object"""
        mode = self.variables.default_values.mode
        radio_buttons = self.ui_elements.radio_buttons
        for item in radio_buttons:
            radio_button = radio_buttons.get(item)
            if isinstance(radio_button, QRadioButton):
                if mode == item:
                    radio_button.setChecked(True)
                else:
                    radio_button.setChecked(False)

    def disable_exclude(self) -> None:
        """Disables excluded_table in case of included_tables is not empty"""
        if self.ui_elements.line_edits.included_tables.text():
            self.ui_elements.line_edits.excluded_tables.setEnabled(False)
        else:
            self.ui_elements.line_edits.excluded_tables.setEnabled(True)


def set_value(widget, store, key, value_type) -> None:
    """Sets value from widget to some variable"""
    value = Configuration.transform_text(widget)
    if value_type is list:
        items = value if isinstance(value, list) else [value]
        store.update({key: [str(item) for item in items if str(item)]})
    elif value_type is str:
        store.update({key: str(value)})
    elif value_type is int:
        try:
            store.update({key: int(value)})
        except (TypeError, ValueError):
            pass


def set_tables_value(widget, tables, key) -> None:
    """Fills tables.included / tables.excluded dict ({table: [columns]})
    from comma-separated widget text. Column values are taken from tables.all
    reflection so that textChanged does not wipe already known columns (U1)."""
    names = Configuration.transform_text(widget)
    if isinstance(names, str):
        names = [names] if names else []
    reflected = getattr(tables, "all", None) or {}
    tables.__dict__.update({key: {str(name): reflected.get(str(name)) or [] for name in names}})
