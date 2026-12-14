"""Local library detection used by ``pycmkr adddep``."""

import glob
import os
import shutil
import subprocess
from pathlib import Path
from typing import Iterable

from .platform_utils import is_macos, is_windows


def paths_have_pattern(paths: Iterable[Path], patterns: Iterable[str]) -> bool:
    for candidate in paths:
        if not candidate.is_dir():
            continue
        for pattern in patterns:
            if list(candidate.glob(pattern)):
                return True
    return False


def headers_found(paths: Iterable[Path], name: str) -> bool:
    header_patterns = [
        f"{name}.h",
        os.path.join(name, f"{name}.h"),
        os.path.join(name, "*.h"),
    ]
    return paths_have_pattern(paths, header_patterns)


def pkg_config_exists(name: str) -> bool:
    if not shutil.which("pkg-config"):
        return False
    try:
        result = subprocess.run(
            ["pkg-config", "--exists", name],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except OSError:
        return False
    return result.returncode == 0


def parse_env_paths(var_names: Iterable[str]) -> list[Path]:
    paths: list[Path] = []
    for var_name in var_names:
        value = os.environ.get(var_name)
        if not value:
            continue
        for entry in value.split(os.pathsep):
            entry = entry.strip()
            if entry:
                paths.append(Path(entry))
    return paths


def fallback_paths(
    env_vars: Iterable[str],
    default_paths: Iterable[str],
    glob_patterns: Iterable[str],
) -> list[Path]:
    env_paths = parse_env_paths(env_vars)
    if env_paths:
        return env_paths
    paths = [Path(item) for item in default_paths]
    for pattern in glob_patterns:
        paths.extend(Path(match) for match in glob.glob(pattern))
    return paths


def local_dependency_found(name: str) -> bool:
    if pkg_config_exists(name):
        return True
    if is_windows():
        return windows_dependency_found(name)
    if is_macos():
        return macos_dependency_found(name)
    return linux_dependency_found(name)


def windows_dependency_found(name: str) -> bool:
    lib_paths = parse_env_paths(["LIB"])
    include_paths = parse_env_paths(["INCLUDE"])
    bin_paths = parse_env_paths(["PATH"])
    lib_patterns = [
        f"{name}.lib",
        f"lib{name}.lib",
        f"{name}.dll",
        f"lib{name}.a",
    ]
    if paths_have_pattern(lib_paths, lib_patterns):
        return True
    if paths_have_pattern(bin_paths, [f"{name}.dll"]):
        return True
    return headers_found(include_paths, name)


def macos_dependency_found(name: str) -> bool:
    lib_paths = fallback_paths(
        ["LIBRARY_PATH", "DYLD_LIBRARY_PATH"],
        [
            "/usr/local/lib",
            "/opt/homebrew/lib",
            "/usr/lib",
            "/opt/local/lib",
        ],
        ["/opt/homebrew/*/lib", "/opt/local/*/lib"],
    )
    include_paths = fallback_paths(
        ["CPATH", "C_INCLUDE_PATH", "CPLUS_INCLUDE_PATH"],
        [
            "/usr/local/include",
            "/opt/homebrew/include",
            "/usr/include",
            "/opt/local/include",
        ],
        ["/opt/homebrew/*/include", "/opt/local/*/include"],
    )
    lib_patterns = [f"lib{name}.dylib", f"lib{name}.a", f"{name}.dylib"]
    if paths_have_pattern(lib_paths, lib_patterns):
        return True
    return headers_found(include_paths, name)


def linux_dependency_found(name: str) -> bool:
    lib_paths = fallback_paths(
        ["LIBRARY_PATH", "LD_LIBRARY_PATH"],
        [
            "/usr/lib",
            "/usr/local/lib",
            "/usr/lib64",
            "/usr/local/lib64",
            "/opt/lib",
            "/opt/local/lib",
        ],
        ["/opt/*/lib", "/opt/*/lib64"],
    )
    include_paths = fallback_paths(
        ["CPATH", "C_INCLUDE_PATH", "CPLUS_INCLUDE_PATH"],
        ["/usr/include", "/usr/local/include", "/opt/include", "/opt/local/include"],
        ["/opt/*/include"],
    )
    lib_patterns = [
        f"lib{name}.so*",
        f"lib{name}.a",
        f"{name}.so*",
        f"{name}.a",
    ]
    if paths_have_pattern(lib_paths, lib_patterns):
        return True
    return headers_found(include_paths, name)
