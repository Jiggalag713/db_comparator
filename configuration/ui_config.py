"""Module intended for storing UIElements class"""

from typing import Dict

from PyQt5.QtWidgets import QCheckBox
from PyQt5.QtWidgets import QRadioButton
from configuration.localization import tr
from ui_elements.buttons import Buttons
from ui_elements.elements_position import ElementPositions
from ui_elements.labels import Labels
from ui_elements.line_edits import LineEdits

CHECK_BOX_TEXTS: Dict[str, str] = {
    "check_schema": "Compare schema",
    "check_reports": "Reports",
    "fail_fast": "Only first error",
    "check_entities": "Entities and others",
    "export_csv": "Export CSV",
    "check_indexes": "Compare indexes",
    "check_constraints": "Compare constraints",
    "check_triggers": "Compare triggers",
    "check_views": "Compare views",
}

RADIO_BUTTON_TEXTS: Dict[str, str] = {
    "day-sum": "Day summary",
    "section-sum": "Section summary",
    "detailed": "Detailed",
}


class UIElements:
    """Class make together all UI elements"""

    def __init__(self):
        self.labels: Labels = Labels()
        self.line_edits: LineEdits = LineEdits()
        self.checkboxes: Dict = {key: QCheckBox(text) for key, text in CHECK_BOX_TEXTS.items()}
        self.checkboxes_states(True)

        self.buttons: Buttons = Buttons()
        self.radio_buttons: Dict = {
            key: QRadioButton(text) for key, text in RADIO_BUTTON_TEXTS.items()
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
                tr("If you set this option, program " "will compare also schemas of dbs")
            )
        fail_fast = self.checkboxes.get("fail_fast")
        if isinstance(fail_fast, QCheckBox):
            fail_fast.setToolTip(
                tr("If you set this option, comparing " "will be finished after first error")
            )
        export_csv = self.checkboxes.get("export_csv")
        if isinstance(export_csv, QCheckBox):
            export_csv.setToolTip(
                tr("Write CSV files with differing rows next to the HTML reports")
            )
        kind_tooltips = {
            "check_indexes": tr("Compare indexes of the tables (part of the schema check)"),
            "check_constraints": tr(
                "Compare PK/UNIQUE/FOREIGN KEY constraints of the tables "
                "(part of the schema check)"
            ),
            "check_triggers": tr("Compare triggers of the tables (part of the schema check)"),
            "check_views": tr("Compare views of the databases (part of the schema check)"),
        }
        for key, tooltip in kind_tooltips.items():
            check_box = self.checkboxes.get(key)
            if isinstance(check_box, QCheckBox):
                check_box.setToolTip(tooltip)

    def retranslate(self) -> None:
        """Re-applies localized texts after a language switch (issue #142)"""
        for key, english in CHECK_BOX_TEXTS.items():
            check_box = self.checkboxes.get(key)
            if isinstance(check_box, QCheckBox):
                check_box.setText(tr(english))
        for key, english in RADIO_BUTTON_TEXTS.items():
            radio_button = self.radio_buttons.get(key)
            if isinstance(radio_button, QRadioButton):
                radio_button.setText(tr(english))
        if self.positions.schema_group is not None:
            self.positions.schema_group.setTitle(tr("Schema comparison"))
        if self.positions.source_group is not None:
            self.positions.source_group.setTitle(tr("Source"))
        if self.positions.target_group is not None:
            self.positions.target_group.setTitle(tr("Target"))
        self.set_checkboxes_tooltips()
