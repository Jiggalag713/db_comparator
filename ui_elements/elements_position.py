"""Module contains class intended for positioning main window UI elements"""

from PyQt5.QtWidgets import QGridLayout, QGroupBox

from configuration.localization import tr


class ElementPositions:
    """Class for positioning UI elements of main window"""

    def __init__(self):
        self.grid: QGridLayout = QGridLayout()
        self.grid.setSpacing(10)
        self.schema_group: QGroupBox | None = None

    def locate_labels_line_edits(self, labels, line_edits) -> None:
        """Method locates elements of main window on a grid"""
        self.grid.addWidget(labels.prod.host, 0, 0)
        self.grid.addWidget(line_edits.prod.host, 0, 1)
        self.grid.addWidget(labels.prod.port, 1, 0)
        self.grid.addWidget(line_edits.prod.port, 1, 1)
        self.grid.addWidget(labels.prod.user, 2, 0)
        self.grid.addWidget(line_edits.prod.user, 2, 1)
        self.grid.addWidget(labels.prod.password, 3, 0)
        self.grid.addWidget(line_edits.prod.password, 3, 1)
        self.grid.addWidget(labels.prod.base, 4, 0)
        self.grid.addWidget(line_edits.prod.base, 4, 1)
        self.grid.addWidget(labels.test.host, 0, 2)
        self.grid.addWidget(line_edits.test.host, 0, 3)
        self.grid.addWidget(labels.test.port, 1, 2)
        self.grid.addWidget(line_edits.test.port, 1, 3)
        self.grid.addWidget(labels.test.user, 2, 2)
        self.grid.addWidget(line_edits.test.user, 2, 3)
        self.grid.addWidget(labels.test.password, 3, 2)
        self.grid.addWidget(line_edits.test.password, 3, 3)
        self.grid.addWidget(labels.test.base, 4, 2)
        self.grid.addWidget(line_edits.test.base, 4, 3)
        self.grid.addWidget(labels.prod.engine, 5, 0)
        self.grid.addWidget(line_edits.prod.engine, 5, 1)
        self.grid.addWidget(labels.test.engine, 5, 2)
        self.grid.addWidget(line_edits.test.engine, 5, 3)
        self.grid.addWidget(labels.included_tables, 7, 0)
        self.grid.addWidget(line_edits.included_tables, 7, 1)
        self.grid.addWidget(labels.excluded_tables, 8, 0)
        self.grid.addWidget(line_edits.excluded_tables, 8, 1)
        self.grid.addWidget(labels.excluded_columns, 9, 0)
        self.grid.addWidget(line_edits.excluded_columns, 9, 1)
        # Workers selector (issue #130): row 12, right of the check boxes
        self.grid.addWidget(labels.workers, 12, 2)
        self.grid.addWidget(line_edits.workers, 12, 3)

    def locate_other(self, checkboxes, buttons) -> None:
        """Method locates checkboxes and buttons of main window on a grid"""
        # Engine selectors took row 5 (issue #109), check buttons moved to row 6.
        self.grid.addWidget(buttons.btn_check_prod, 6, 1)
        self.grid.addWidget(buttons.btn_check_test, 6, 3)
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
        self.grid.addWidget(self.schema_group, 11, 0, 3, 2)
        self.grid.addWidget(checkboxes.get("export_csv"), 10, 0)
        self.grid.addWidget(checkboxes.get("fail_fast"), 10, 1)
        self.grid.addWidget(buttons.btn_clear_all, 10, 2)
        self.grid.addWidget(buttons.btn_advanced, 10, 3)
        self.grid.addWidget(buttons.btn_set_configuration, 11, 3)
