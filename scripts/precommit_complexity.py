"""Pre-commit helper: runs xenon and complexipy gates on all tracked files.

Mirrors the Makefile 'complexity' target but does not require make,
so it works as a pre-commit hook on any machine with the project
environment installed.
"""

import shutil
import subprocess
import sys
import sysconfig
from pathlib import Path
from typing import List


def tracked_python_files() -> List[str]:
    """Returns the list of python files tracked by git."""
    result = subprocess.run(
        ["git", "ls-files", "*.py"],
        capture_output=True,
        text=True,
        check=True,
    )
    return result.stdout.split()


def run_gate(command: List[str]) -> None:
    """Runs a gate command, aborting the hook if it fails."""
    completed = subprocess.run(command, check=False)
    if completed.returncode != 0:
        sys.exit(completed.returncode)


def locate_complexipy() -> str:
    """Finds the complexipy executable: PATH first, then the scripts directory."""
    found = shutil.which("complexipy")
    if found:
        return found
    candidate = Path(sysconfig.get_path("scripts")) / "complexipy.exe"
    if candidate.exists():
        return str(candidate)
    raise FileNotFoundError(
        "complexipy executable not found on PATH or in the Python scripts directory"
    )


def main() -> None:
    """Runs xenon and complexipy gates over tracked python files."""
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    files = tracked_python_files()
    run_gate(
        [
            sys.executable,
            "-m",
            "xenon",
            "--max-absolute",
            "C",
            "--max-modules",
            "B",
            "--max-average",
            "B",
            *files,
        ]
    )
    run_gate(
        [
            sys.executable,
            locate_complexipy(),
            *files,
            "--max-complexity-allowed",
            "25",
            "--color",
            "no",
        ]
    )


if __name__ == "__main__":
    main()
