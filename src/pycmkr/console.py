"""Console output and subprocess execution."""

import shlex
import subprocess
import sys
from pathlib import Path
from typing import Mapping, Optional, Sequence


def info(message: str) -> None:
    """Print a standard informational message."""
    print(f"[pycmkr] {message}")


def error(message: str) -> None:
    """Print a standardized error message to stderr."""
    print(f"error: {message}", file=sys.stderr)


def run_cmd(
    cmd: Sequence[str],
    cwd: Optional[Path] = None,
    env: Optional[Mapping[str, str]] = None,
) -> int:
    """Run a subprocess command and return the exit code."""
    print("+", " ".join(shlex.quote(part) for part in cmd))
    try:
        subprocess.run(cmd, cwd=str(cwd) if cwd else None, check=True, env=env)
    except FileNotFoundError:
        error(f"command not found: {cmd[0]}. Install it or add it to PATH.")
        return 127
    except subprocess.CalledProcessError as exc:
        error(f"command failed with exit code {exc.returncode}")
        return exc.returncode
    return 0
