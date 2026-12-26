"""Module intended to store ElementPosition class for advanced
settings window"""

from PyQt5.QtWidgets import QGridLayout


class ElementPositions:
    """Class intended ti store positions of elements for advanced
    settings window

    Dead options (issue #103): comparing_step, depth_report_check,
    retry_attempts, table_timeout, strings_amount and path_to_logs are
    never read by the engine, so their labels and line edits stay
    constructed (config round-trip keeps working) but are not placed
    on the grid."""

    def __init__(self):
        self.grid: QGridLayout = QGridLayout()
        self.grid.setSpacing(10)

    def locate_elements(self, labels, line_edits, combo_box, buttons) -> None:
        """Method locates elements on a grid"""
        self.locate_labels(labels)
        self.locate_line_edits(line_edits)
        self.locate_combo_box(combo_box)
        self.locate_buttons(buttons)

    def locate_labels(self, labels) -> None:
        """Method intended for location labels"""
        self.grid.addWidget(labels.text_labels.get("logging_level_label"), 0, 0)
        self.grid.addWidget(labels.text_labels.get("schema_columns_label"), 1, 0)

    def locate_line_edits(self, line_edits) -> None:
        """Method intended for location line_edits"""
        self.grid.addWidget(line_edits.schema_columns, 1, 1)

    def locate_buttons(self, buttons) -> None:
        """Method intended for location line_edits"""
        self.grid.addWidget(buttons.get("btn_ok"), 2, 0)
        self.grid.addWidget(buttons.get("btn_cancel"), 2, 1)
        self.grid.addWidget(buttons.get("btn_reset"), 3, 0)

    def locate_combo_box(self, combo_box) -> None:
        """Method intended for location combo_box"""
        self.grid.addWidget(combo_box, 0, 1)
