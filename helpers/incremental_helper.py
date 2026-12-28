"""Helpers for incremental (watermark) comparisons, issue #131.

Watermark marks are stored between runs in a single JSON file next to the
application service directory, so a repeated run can compare only rows newer
than the saved mark. The file is updated atomically under a lock, because
parallel workers (#130) may update marks for different tables concurrently.
"""

import json
import os
import threading
from typing import Any, Dict, Optional

_LOCK = threading.Lock()

MARKS_FILE_NAME = "watermark_marks.json"


def marks_path(service_dir: str) -> str:
    """Returns the stable path of the watermark marks file"""
    return os.path.join(service_dir, MARKS_FILE_NAME)


def load_marks(path: str, logger: Any = None) -> Dict[str, Any]:
    """Loads stored marks; missing or corrupt file yields an empty dict"""
    if not path or not os.path.isfile(path):
        return {}
    try:
        with open(path, "r", encoding="utf-8") as file:
            data = json.load(file)
    except (OSError, ValueError) as err:
        if logger is not None:
            logger.warning("Watermark marks file %s could not be read: %s", path, err)
        return {}
    if not isinstance(data, dict):
        if logger is not None:
            logger.warning("Watermark marks file %s has unexpected format, ignored", path)
        return {}
    return data


def update_mark(path: str, table: str, value: Optional[Any], logger: Any = None) -> None:
    """Stores the mark for one table atomically; None value is skipped (#131).

    Marks must survive a JSON round-trip: values JSON cannot represent
    natively (e.g. datetime from max() over a timestamp watermark column)
    are serialized via str, and the ISO string later compares correctly
    against timestamp columns. A failed write removes the temporary file."""
    if not path or value is None:
        return
    with _LOCK:
        marks = load_marks(path, logger)
        marks[table] = value
        directory = os.path.dirname(path)
        if directory:
            os.makedirs(directory, exist_ok=True)
        temporary = f"{path}.tmp"
        try:
            with open(temporary, "w", encoding="utf-8") as file:
                json.dump(marks, file, ensure_ascii=False, indent=2, default=str)
            os.replace(temporary, path)
        finally:
            if os.path.isfile(temporary):
                os.remove(temporary)
