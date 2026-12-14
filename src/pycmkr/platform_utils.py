"""Platform switches and executable naming."""

import os
import sys
import sysconfig

from .constants import DEFAULT_EXECUTABLE_SUFFIX


def is_windows() -> bool:
    return os.name == "nt"


def is_macos() -> bool:
    return sys.platform == "darwin"


def exe_suffix() -> str:
    suffix = sysconfig.get_config_var("EXE_SUFFIX")
    if suffix:
        return suffix
    return DEFAULT_EXECUTABLE_SUFFIX if is_windows() else ""


def exe_name(target: str) -> str:
    suffix = exe_suffix()
    return f"{target}{suffix}" if suffix else target
