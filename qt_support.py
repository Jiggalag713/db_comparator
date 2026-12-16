"""Helper deciding whether Qt GUI tests can run in the current environment"""

import functools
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
    "QApplication is unavailable: headless or broken Qt environment. "
    "On a desktop machine the tests run offscreen; see README 'UI tests'"
)


@functools.lru_cache(maxsize=None)
def qapplication_supported() -> bool:
    """Returns True if QApplication can be created in this environment.

    Probes in a subprocess with the offscreen platform, so a broken Qt GUI
    environment (headless CI without Qt libs, agent sandbox) skips UI tests
    instead of crashing the test process. Also pins QT_QPA_PLATFORM=offscreen
    for the current process when it is not set explicitly."""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    try:
        result = subprocess.run(
            [sys.executable, "-c", PROBE_CODE], capture_output=True, timeout=60, check=False
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return result.returncode == 0
