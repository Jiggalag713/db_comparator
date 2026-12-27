"""Module contains class with buttons of main window"""

from PyQt5.QtWidgets import QPushButton

from configuration.localization import tr


class Buttons:
    """Class contains buttons of main window"""

    def __init__(self):
        self.btn_set_configuration = QPushButton("       Compare!       ")
        self.btn_set_configuration.setEnabled(False)
        self.btn_clear_all = QPushButton("Clear all")
        self.btn_advanced = QPushButton("Advanced")
        self.btn_check_prod = QPushButton("Check source")
        self.btn_check_test = QPushButton("Check target")
        self.set_tooltips()

    def set_tooltips(self) -> None:
        """Method intended for setting tooltips"""
        self.btn_clear_all.setToolTip(tr("Reset all fields to default values"))
        self.btn_set_configuration.setToolTip(tr("Start comparing of dbs"))

    def retranslate(self) -> None:
        """Re-applies localized texts after a language switch (issue #142)"""
        self.btn_set_configuration.setText(tr("       Compare!       "))
        self.btn_clear_all.setText(tr("Clear all"))
        self.btn_advanced.setText(tr("Advanced"))
        self.btn_check_prod.setText(tr("Check source"))
        self.btn_check_test.setText(tr("Check target"))
        self.set_tooltips()
