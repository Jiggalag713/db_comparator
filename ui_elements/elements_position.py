"""Module contains class intended for positioning main window UI elements"""

from PyQt5.QtWidgets import QGridLayout, QGroupBox

from configuration.localization import tr

# Field names shared by the labels and line edits of one connection side
# (bare 'password' is an attribute name, not a credential value).
CONNECTION_FIELDS = ("host", "port", "user", "password", "base", "engine")


class ElementPositions:
    """Class for positioning UI elements of main window"""

    def __init__(self):
        self.grid: QGridLayout = QGridLayout()
        self.grid.setSpacing(10)
        self.schema_group: QGroupBox | None = None
        self.source_group: QGroupBox | None = None
        self.target_group: QGroupBox | None = None

    def locate_labels_line_edits(self, labels, line_edits) -> None:
        """Method locates elements of main window on a grid"""
        # Connection inputs of each side live in their own highlighted
        # block (issue #149): Source (prod) on the left, Target (test)
        # on the right.
        self.source_group = _connection_group(tr("Source"), labels.prod, line_edits.prod)
        self.target_group = _connection_group(tr("Target"), labels.test, line_edits.test)
        self.grid.addWidget(self.source_group, 0, 0)
        self.grid.addWidget(self.target_group, 0, 1)
        self.grid.addWidget(labels.included_tables, 2, 0)
        self.grid.addWidget(line_edits.included_tables, 2, 1)
        self.grid.addWidget(labels.excluded_tables, 3, 0)
        self.grid.addWidget(line_edits.excluded_tables, 3, 1)
        self.grid.addWidget(labels.excluded_columns, 4, 0)
        self.grid.addWidget(line_edits.excluded_columns, 4, 1)
        # Workers selector (issue #130): row 7, right of the schema block
        self.grid.addWidget(labels.workers, 7, 2)
        self.grid.addWidget(line_edits.workers, 7, 3)

    def locate_other(self, checkboxes, buttons) -> None:
        """Method locates checkboxes and buttons of main window on a grid"""
        # Connection check buttons sit under their group (issue #149).
        self.grid.addWidget(buttons.btn_check_prod, 1, 0)
        self.grid.addWidget(buttons.btn_check_test, 1, 1)
        # check_reports/check_entities checkboxes and the report-type radio
        # buttons are intentionally NOT placed on the grid (issue #103):
        # the engine never reads them; widgets stay alive so saved configs
        # keep round-tripping their values.
        # The schema-family check boxes live in one highlighted block
        # (issue #141): Compare schema is the hierarchical parent of the
        # four schema-object toggles.
        schema_layout: QGridLayout = QGridLayout()
        schema_layout.setSpacing(5)
        schema_layout.addWidget(checkboxes.get("check_schema"), 0, 0)
        schema_layout.addWidget(checkboxes.get("check_indexes"), 0, 1)
        schema_layout.addWidget(checkboxes.get("check_constraints"), 1, 0)
        schema_layout.addWidget(checkboxes.get("check_triggers"), 1, 1)
        schema_layout.addWidget(checkboxes.get("check_views"), 2, 0)
        self.schema_group = QGroupBox(tr("Schema comparison"))
        self.schema_group.setLayout(schema_layout)
        self.grid.addWidget(self.schema_group, 6, 0, 3, 2)
        self.grid.addWidget(checkboxes.get("export_csv"), 5, 0)
        self.grid.addWidget(checkboxes.get("fail_fast"), 5, 1)
        self.grid.addWidget(buttons.btn_clear_all, 5, 2)
        self.grid.addWidget(buttons.btn_advanced, 5, 3)
        self.grid.addWidget(buttons.btn_set_configuration, 6, 3)


def _connection_group(title, labels, line_edits) -> QGroupBox:
    """Builds one QGroupBox holding the host/port/user/password/base/engine
    pairs of a single side (issue #149)"""
    layout: QGridLayout = QGridLayout()
    layout.setSpacing(5)
    for row, field in enumerate(CONNECTION_FIELDS):
        layout.addWidget(getattr(labels, field), row, 0)
        layout.addWidget(getattr(line_edits, field), row, 1)
    group = QGroupBox(title)
    group.setLayout(layout)
    return group
