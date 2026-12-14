"""Helper deciding whether Qt GUI tests can run in the current environment"""
import functools
import os
import subprocess
import sys

PROBE_CODE = ('import sys; from PyQt5.QtWidgets import QApplication; '
              'app = QApplication(sys.argv); sys.exit(0)')


@functools.lru_cache(maxsize=None)
def qapplication_supported() -> bool:
    """Returns True if QApplication can be created in this environment.

    Probes in a subprocess with the offscreen platform, so a broken Qt GUI
    environment (headless CI without Qt libs, agent sandbox) skips UI tests
    instead of crashing the test process. Also pins QT_QPA_PLATFORM=offscreen
    for the current process when it is not set explicitly."""
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    try:
        result = subprocess.run([sys.executable, '-c', PROBE_CODE],
                                capture_output=True, timeout=60, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return result.returncode == 0
