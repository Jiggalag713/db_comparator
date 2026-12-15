"""Pre-commit helper: runs xenon and complexipy gates on all tracked files.

Mirrors the Makefile 'complexity' target but does not require make,
so it works as a pre-commit hook on any machine with the project
environment installed.
"""

import subprocess
import sys
import sysconfig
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
    scripts_dir = sysconfig.get_path("scripts")
    run_gate(
        [
            sys.executable,
            f"{scripts_dir}/complexipy.exe",
            *files,
            "--max-complexity-allowed",
            "25",
            "--color",
            "no",
        ]
    )


if __name__ == "__main__":
    main()
