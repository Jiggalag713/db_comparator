"""Module intended for storing UIElements class"""

from typing import Dict

from PyQt5.QtWidgets import QCheckBox
from PyQt5.QtWidgets import QRadioButton
from ui_elements.buttons import Buttons
from ui_elements.elements_position import ElementPositions
from ui_elements.labels import Labels
from ui_elements.line_edits import LineEdits


class UIElements:
    """Class make together all UI elements"""

    def __init__(self):
        self.labels: Labels = Labels()
        self.line_edits: LineEdits = LineEdits()
        self.checkboxes: Dict = {
            "check_schema": QCheckBox("Compare schema"),
            "check_reports": QCheckBox("Reports"),
            "fail_fast": QCheckBox("Only first error"),
            "check_entities": QCheckBox("Entities and others"),
            "export_csv": QCheckBox("Export CSV"),
            "check_indexes": QCheckBox("Compare indexes"),
            "check_constraints": QCheckBox("Compare constraints"),
            "check_triggers": QCheckBox("Compare triggers"),
            "check_views": QCheckBox("Compare views"),
        }
        self.checkboxes_states(True)

        self.buttons: Buttons = Buttons()
        self.radio_buttons: Dict = {
            "day-sum": QRadioButton("Day summary"),
            "section-sum": QRadioButton("Section summary"),
            "detailed": QRadioButton("Detailed"),
        }
        self.positions: ElementPositions = ElementPositions()
        self.positions.locate_labels_line_edits(self.labels, self.line_edits)
        self.positions.locate_other(self.checkboxes, self.buttons)

    def checkboxes_states(self, is_toggled) -> None:
        """Method intended for setting checkboxes states"""
        for key in [
            "check_schema",
            "check_reports",
            "check_entities",
            "check_indexes",
            "check_constraints",
            "check_triggers",
            "check_views",
        ]:
            check_box = self.checkboxes.get(key)
            if isinstance(check_box, QCheckBox):
                check_box.setChecked(is_toggled)

    def set_checkboxes_tooltips(self) -> None:
        """Method intended for setting tooltips to checkboxes"""
        check_schema = self.checkboxes.get("check_schema")
        if isinstance(check_schema, QCheckBox):
            check_schema.setToolTip(
                "If you set this option, program " "will compare also schemas of dbs"
            )
        fail_fast = self.checkboxes.get("fail_fast")
        if isinstance(fail_fast, QCheckBox):
            fail_fast.setToolTip(
                "If you set this option, comparing " "will be finished after first error"
            )
        export_csv = self.checkboxes.get("export_csv")
        if isinstance(export_csv, QCheckBox):
            export_csv.setToolTip("Write CSV files with differing rows next to the HTML reports")
        kind_tooltips = {
            "check_indexes": "Compare indexes of the tables (part of the schema check)",
            "check_constraints": (
                "Compare PK/UNIQUE/FOREIGN KEY constraints of the tables "
                "(part of the schema check)"
            ),
            "check_triggers": "Compare triggers of the tables (part of the schema check)",
            "check_views": "Compare views of the databases (part of the schema check)",
        }
        for key, tooltip in kind_tooltips.items():
            check_box = self.checkboxes.get(key)
            if isinstance(check_box, QCheckBox):
                check_box.setToolTip(tooltip)
