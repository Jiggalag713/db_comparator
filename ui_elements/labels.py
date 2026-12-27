"""Module contains class with labels implementation of main window"""

from PyQt5.QtWidgets import QLabel


class Labels:  # pylint: disable=too-few-public-methods
    """Class contains labels implementation of main window"""

    def __init__(self):
        self.prod: SqlLabels = SqlLabels("prod")
        self.test: SqlLabels = SqlLabels("test")
        self.checking_mode: QLabel = QLabel("Checking mode:")
        self.included_tables: QLabel = QLabel("Included tables:")
        self.excluded_tables: QLabel = QLabel("Excluded tables:")
        self.excluded_columns: QLabel = QLabel("Excluded columns:")
        self.workers: QLabel = QLabel("Workers:")
        self.set_tooltips()

    def set_tooltips(self) -> None:
        """Method intended for setting tooltips to UI labels elements"""
        self.included_tables.setToolTip(
            "Set comma-separated list of " "tables, which should be compared"
        )
        self.excluded_tables.setToolTip("Set tables, which should not be checked")
        self.excluded_columns.setToolTip(
            "Set columns, which should not " "be compared during checking"
        )
        self.workers.setToolTip("Number of tables compared in parallel (1 = sequential)")
        self.checking_mode.setToolTip("Select type of checking")


class SqlLabels:  # pylint: disable=too-few-public-methods,too-many-instance-attributes
    """Intended for specific labels, related to sql variables"""

    DISPLAY_WORDS = {"prod": "Source", "test": "Target"}

    def __init__(self, instance_type: str):
        self.instance_type: str = instance_type
        self.word: str = self.DISPLAY_WORDS.get(instance_type, instance_type.capitalize())
        self.host: QLabel = QLabel(f"{self.word} host")
        self.port: QLabel = QLabel(f"{self.word} port")
        self.user: QLabel = QLabel(f"{self.word} user")
        self.password: QLabel = QLabel(f"{self.word} password")
        self.base: QLabel = QLabel(f"{self.word} database")
        self.engine: QLabel = QLabel(f"{self.word} engine")
        self.set_tooltips()
        self.prepare_labels()

    def set_tooltips(self) -> None:
        """Method sets tooltips on sql-related labels"""
        self.host.setToolTip(
            f"Input host, where the {self.word.lower()} database is located.\n"
            "Example: db.example.com"
        )
        self.user.setToolTip(
            f"Input user for connection to the {self.word.lower()} database.\n" "Example: user"
        )
        self.password.setToolTip(
            f"Input password of the user for connection " f"to the {self.word.lower()} database"
        )
        self.base.setToolTip(f"Input the {self.word.lower()} database name.\n" "Example: shop")

    def prepare_labels(self) -> None:
        """Method intended for some label logic"""
        self.base.hide()
