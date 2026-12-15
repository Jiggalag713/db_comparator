"""Module contains custom clickable line edit class"""

from PyQt5.QtCore import pyqtSignal, QEvent, Qt
from PyQt5.QtWidgets import QLineEdit


class ClickableLineEdit(QLineEdit):
    """Class implements custom clickable line edit"""

    clicked = pyqtSignal()

    def event(self, event):
        """Emits clicked on left mouse button press"""
        if (
            event.type() == QEvent.Type.MouseButtonPress
            and event.button() == Qt.LeftButton  # type: ignore[attr-defined]
            and self.isEnabled()
        ):
            self.clicked.emit()
        return super().event(event)
