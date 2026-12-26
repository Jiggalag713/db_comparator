"""Recent configuration files store backed by QSettings (issue #109)"""

from PyQt5.QtCore import QSettings

MAX_RECENT_CONFIGS = 6
SETTINGS_ORG = "Jiggalag713"
SETTINGS_APP = "db_comparator"
SETTINGS_KEY = "recent_configs"


class RecentConfigs:
    """Keeps the list of recently opened configuration files.

    The list persists between application runs through QSettings; the
    most recently used file comes first and duplicates move to the top
    instead of appearing twice."""

    def __init__(self, settings: QSettings | None = None):
        self.settings: QSettings = settings or QSettings(SETTINGS_ORG, SETTINGS_APP)

    def paths(self) -> list[str]:
        """Returns remembered file names, most recent first"""
        raw = self.settings.value(SETTINGS_KEY, [])
        if isinstance(raw, str):
            return [raw]
        return [str(path) for path in (raw or [])]

    def remember(self, file_name: str) -> None:
        """Puts the file on top of the list, deduplicating and capping it"""
        if not file_name:
            return
        rest = [path for path in self.paths() if path != file_name]
        self.settings.setValue(SETTINGS_KEY, [file_name] + rest[: MAX_RECENT_CONFIGS - 1])
        self.settings.sync()
