"""Module contains class intended for storing default variables"""

from typing import List


class DefaultValues:  # pylint: disable=too-many-instance-attributes
    """Class intended for storing default variables"""

    def __init__(self):
        self.checks_customization = {
            "check_schema": True,
            "fail_fast": False,
            "check_reports": True,
            "check_entities": True,
            "export_csv": False,
            "check_indexes": True,
            "check_constraints": True,
            "check_triggers": True,
            "check_views": True,
        }
        self.constants: dict = {
            "comparing_step": 10000,
            "depth_report_check": 7,
            "retry_attempts": 5,
            "table_timeout": 5,
            "strings_amount": 1000,
            "workers": 1,
            # Max rows written to one CSV export; 0 = unlimited (issue #132)
            "csv_max_rows": 0,
            # Non-public PostgreSQL schema for both sides; '' = 'public' (issue #135)
            "pg_schema": "",
        }
        self.schema_columns: List[str] = []
        self.language = "en"
        self.mode = "detailed"
        self.keys: dict = {}
        self.watermarks: dict = {}
        self.checksums: dict = {}
        # Path to a custom jinja2 report template (issue #111); the loaded
        # Template is stored next to it by start() after validation.
        self.report_template: str | None = None
        self.report_template_rendered: object | None = None
        self.selected_schema_columns: List[str] = [
            "COLUMN_NAME",
            "ORDINAL_POSITION",
            "COLUMN_DEFAULT",
            "IS_NULLABLE",
            "DATA_TYPE",
            "CHARACTER_MAXIMUM_LENGTH",
            "CHARACTER_OCTET_LENGTH",
            "NUMERIC_PRECISION",
            "NUMERIC_SCALE",
            "DATETIME_PRECISION",
            "CHARACTER_SET_NAME",
            "COLLATION_NAME",
            "GENERATION_EXPRESSION",
        ]

    def set_default_values(self, checkboxes, radio_buttons) -> None:
        """Method sets default values to some UI elements on main window."""
        self.check_boxes_default_values(checkboxes)
        self.radio_buttons_default_values(radio_buttons)

    def check_boxes_default_values(self, checkboxes) -> None:
        """Method sets default values for check_boxes"""
        checkboxes.get("check_schema").setChecked(self.checks_customization.get("check_schema"))
        checkboxes.get("fail_fast").setChecked(self.checks_customization.get("fail_fast"))
        checkboxes.get("check_reports").setChecked(self.checks_customization.get("check_reports"))
        checkboxes.get("check_entities").setChecked(self.checks_customization.get("check_entities"))
        checkboxes.get("export_csv").setChecked(self.checks_customization.get("export_csv"))
        checkboxes.get("check_indexes").setChecked(self.checks_customization.get("check_indexes"))
        checkboxes.get("check_constraints").setChecked(
            self.checks_customization.get("check_constraints")
        )
        checkboxes.get("check_triggers").setChecked(self.checks_customization.get("check_triggers"))
        checkboxes.get("check_views").setChecked(self.checks_customization.get("check_views"))

    @staticmethod
    def radio_buttons_default_values(radio_buttons) -> None:
        """Method sets default values for radio_buttons.
        UI default is aligned with default_values.mode ('detailed')"""
        radio_buttons.get("day-sum").setChecked(False)
        radio_buttons.get("section-sum").setChecked(False)
        radio_buttons.get("detailed").setChecked(True)
