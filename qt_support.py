"""Helper deciding whether Qt GUI tests can run in the current environment"""

import functools
import importlib.util
import os
import subprocess
import sys

# qInstallMessageHandler replaces the default Qt fatal handler, which on
# Windows pops up a native "no Qt platform plugin could be initialized"
# MessageBox on every probe run. Exiting hard keeps the probe silent.
FATAL_SILENCER = (
    "import os, sys\n"
    "from PyQt5.QtCore import qInstallMessageHandler, QtFatalMsg\n"
    "def _silence(mode, context, message):\n"
    "    sys.stderr.write(message)\n"
    "    sys.stderr.flush()\n"
    "    os._exit(3)\n"
    "qInstallMessageHandler(_silence)\n"
)

PROBE_CODE = (
    FATAL_SILENCER + "import sys; from PyQt5.QtWidgets import QApplication; "
    "app = QApplication(sys.argv); sys.exit(0)"
)


# Explains to a human why UI tests were skipped; shown by pytest -rs.
SKIP_REASON = (
    "QApplication is unavailable: headless machine or broken Qt "
    "environment (see README 'UI tests' for local-run details)"
)


def _bundled_wheel_plugin_dir() -> str | None:
    """Returns the Qt plugin directory bundled in the installed PyQt5 wheel.

    Some wheel builds (e.g. PyQt5 5.15.11 with Python 3.14 on Windows) do not
    resolve their own plugin directory via QLibraryInfo ('Could not find the
    Qt platform plugin "windows" in ""'). System-wide installations keep the
    plugins elsewhere, so None is returned when the expected dir is absent."""
    spec = importlib.util.find_spec("PyQt5")
    if spec is None or not spec.submodule_search_locations:
        return None
    candidate = os.path.join(next(iter(spec.submodule_search_locations)), "Qt5", "plugins")
    return candidate if os.path.isdir(candidate) else None


@functools.lru_cache(maxsize=None)
def qapplication_supported() -> bool:
    """Returns True if QApplication can be created in this environment.

    Probes in a subprocess with the offscreen platform, so a broken Qt GUI
    environment (headless CI without Qt libs, agent sandbox) skips UI tests
    instead of crashing the test process. Also pins QT_QPA_PLATFORM=offscreen
    and, for wheel installs that do not resolve their bundled plugins (some
    PyQt5 builds on Windows), QT_PLUGIN_PATH for the current process when
    they are not set explicitly."""
    plugin_dir = _bundled_wheel_plugin_dir()
    if plugin_dir:
        os.environ.setdefault("QT_PLUGIN_PATH", plugin_dir)
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    try:
        result = subprocess.run(
            [sys.executable, "-c", PROBE_CODE], capture_output=True, timeout=60, check=False
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return result.returncode == 0
