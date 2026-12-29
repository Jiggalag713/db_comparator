"""Module intended for storing UIElements class for advanced settings window"""

from typing import Dict

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import QPushButton
from PyQt5.QtWidgets import QComboBox
from configuration.localization import tr
from ui_elements.advanced_elements_position import ElementPositions
from ui_elements.advanced_labels import Labels
from ui_elements.advanced_line_edits import apply_tooltips, make_line_edits


class UIElements:
    """Class make together all UI elements for advanced settings window"""

    def __init__(self):
        self.labels: Labels = Labels()
        self.line_edits = make_line_edits()
        self.combo_boxes: QComboBox = self.get_combo_boxes()
        self.buttons: Dict = {
            "btn_ok": QPushButton("OK"),
            "btn_cancel": QPushButton(tr("Cancel")),
            "btn_reset": QPushButton(tr("Default settings")),
        }
        self.positions: ElementPositions = self.locate_elements()

    @staticmethod
    def get_combo_boxes() -> QComboBox:
        """Method intended to get logging_level combobox on advanced settings window"""
        cb_logging_level: QComboBox = QComboBox()
        cb_logging_level.addItems(["CRITICAL", "ERROR", "WARNING", "INFO", "DEBUG", "NOTSET"])
        index = cb_logging_level.findText("NOTSET", Qt.MatchFixedString)  # type: ignore
        if index >= 0:
            cb_logging_level.setCurrentIndex(index)
        cb_logging_level.setToolTip(
            tr("Messages with this label and higher " "will be written to logs")
        )
        return cb_logging_level

    def locate_elements(self) -> ElementPositions:
        """Method intended for location elements"""
        positions: ElementPositions = ElementPositions()
        positions.locate_elements(self.labels, self.line_edits, self.combo_boxes, self.buttons)
        return positions

    def retranslate(self) -> None:
        """Re-applies localized texts after a language switch (issue #142)"""
        self.labels.retranslate()
        apply_tooltips(self.line_edits)
        self.combo_boxes.setToolTip(
            tr("Messages with this label and higher " "will be written to logs")
        )
        btn_cancel = self.buttons.get("btn_cancel")
        if isinstance(btn_cancel, QPushButton):
            btn_cancel.setText(tr("Cancel"))
        btn_reset = self.buttons.get("btn_reset")
        if isinstance(btn_reset, QPushButton):
            btn_reset.setText(tr("Default settings"))
