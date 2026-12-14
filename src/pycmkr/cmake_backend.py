"""CMake/Ninja backend adapter and executable runner."""

import os
import shutil
from pathlib import Path
from typing import Optional, Sequence, Tuple

from .console import error, info, run_cmd
from .constants import (
    CMAKE_CACHE_FILE_NAME,
    CMAKE_C_COMPILER_PREFIX,
    DEFAULT_CMAKE_GENERATOR,
    WINDOWS_BUILD_CONFIG_DIRS,
)
from .paths import (
    normalize_path_spelling,
    path_is_within,
    realpath_with_missing,
    resolve_path,
)
from .platform_utils import exe_name, is_windows
from .types import PathLike, ResolvedBuildConfig


def is_dangerous_delete_target(
    path: PathLike, project_root: Optional[Path]
) -> bool:
    resolved = resolve_path(path)
    if resolved == Path(resolved.anchor):
        return True
    if resolved == resolve_path(Path.home()):
        return True
    if project_root:
        if resolved == resolve_path(project_root):
            return True
    return False


def clean_build_dir(config: ResolvedBuildConfig) -> int:
    """Remove the build directory if it is safe to do so."""
    path = config["build_dir"]
    project_root = config["project_root"]
    if not project_root:
        error("project root is not set; refusing to remove build dir")
        return 1
    resolved_path = realpath_with_missing(path)
    resolved_root = realpath_with_missing(project_root)
    if not path_is_within(resolved_path, resolved_root):
        error(f"refusing to remove build dir outside project root: {path}")
        return 1
    if path.exists():
        if is_dangerous_delete_target(path, project_root):
            error(f"refusing to remove unsafe build dir at {path}")
            return 1
        if not path.is_dir():
            error(f"build dir path is not a directory: {path}")
            return 1
        info(f"removing {path}")
        try:
            shutil.rmtree(path)
        except OSError as exc:
            error(f"failed to remove {path}: {exc}")
            return 1
        return 0
    else:
        info(f"nothing to clean at {path}")
    return 0


def resolve_generator() -> tuple[int, Optional[str]]:
    """Return ``(status, generator)`` for CMake.

    ``generator`` is ``None`` when CMake should choose its default (Windows
    without Ninja). On Linux/macOS a missing Ninja is an error, not a silent
    fallback.
    """
    if shutil.which("ninja") is None:
        if is_windows():
            return (0, None)
        error("ninja not found; install ninja or add it to PATH")
        return (1, None)
    return (0, DEFAULT_CMAKE_GENERATOR)


def cmake_configure(
    config: ResolvedBuildConfig, compiler: Optional[str] = None
) -> int:
    """Run CMake configure for the project described by ``config``."""
    info("configuring build directory")
    env = None
    if compiler:
        info(f"using compiler {compiler}")
        env = os.environ.copy()
        env["CC"] = compiler
    status, generator = resolve_generator()
    if status != 0:
        return status
    command = [
        "cmake",
        "-S",
        str(config["project_root"]),
        "-B",
        str(config["build_dir"]),
    ]
    if generator:
        command.extend(["-G", generator])
    return run_cmd(command, env=env)


def cmake_build(config: ResolvedBuildConfig) -> int:
    """Build the default target."""
    info("building")
    return run_cmd(["cmake", "--build", str(config["build_dir"])])


def cmake_build_target(config: ResolvedBuildConfig, target: str) -> int:
    """Build a specific target."""
    info(f"building target {target}")
    return run_cmd(
        ["cmake", "--build", str(config["build_dir"]), "--target", target]
    )


def candidate_executable_paths(build_dir: Path, target: str) -> list[Path]:
    name = exe_name(target)
    candidates = [build_dir / name]
    if is_windows():
        candidates.extend(
            build_dir / config / name for config in WINDOWS_BUILD_CONFIG_DIRS
        )
    return candidates


def find_executable_path(build_dir: Path, target: str) -> Optional[Path]:
    for candidate in candidate_executable_paths(build_dir, target):
        if candidate.exists():
            return candidate
    return None


def missing_executable_message(build_dir: Path, target: str) -> str:
    candidates = candidate_executable_paths(build_dir, target)
    search = ", ".join(str(path) for path in candidates)
    return f"missing executable for target '{target}' (searched: {search})"


def run_executable(config: ResolvedBuildConfig, args: Sequence[str]) -> int:
    """Run the configured main executable."""
    target = config["project"]["main_target"]
    exe_path = find_executable_path(config["build_dir"], target)
    if not exe_path:
        error(missing_executable_message(config["build_dir"], target))
        return 1
    info(f"running {exe_path}")
    return run_cmd([str(exe_path), *args])


def run_tests(config: ResolvedBuildConfig, targets: Sequence[str]) -> int:
    """Build and run the configured test targets."""
    for target in targets:
        result = cmake_build_target(config, target)
        if result != 0:
            return result
        test_path = find_executable_path(config["build_dir"], target)
        if not test_path:
            error(missing_executable_message(config["build_dir"], target))
            return 1
        info(f"running {test_path}")
        result = run_cmd([str(test_path)])
        if result != 0:
            return result
    return 0


def normalize_compiler_path(
    compiler: Optional[str],
) -> Tuple[Optional[str], bool]:
    """Resolve a compiler string to a normalized path and existence flag."""
    if not compiler:
        return None, False
    resolved = shutil.which(compiler) if os.sep not in compiler else compiler
    if not resolved:
        return normalize_path_spelling(compiler), False
    if os.path.exists(resolved):
        return os.path.realpath(resolved), True
    return normalize_path_spelling(resolved), False


def read_configured_compiler(build_dir: Path) -> Tuple[Optional[str], bool]:
    """Read the configured compiler from the CMake cache, if present."""
    cache_path = build_dir / CMAKE_CACHE_FILE_NAME
    if not cache_path.exists():
        return None, False
    try:
        with cache_path.open("r", encoding="utf-8") as handle:
            for line in handle:
                if line.startswith(CMAKE_C_COMPILER_PREFIX):
                    value = line.split("=", 1)[1].strip()
                    if not value:
                        return None, False
                    return value, os.path.exists(value)
    except OSError:
        return None, False
    return None, False


def clean_if_compiler_mismatch(
    config: ResolvedBuildConfig, compiler: Optional[str]
) -> None:
    """Clean the build directory when configured and requested compilers differ."""
    if not compiler or not config["build_dir"].exists():
        return
    configured, configured_exists = read_configured_compiler(config["build_dir"])
    requested, requested_exists = normalize_compiler_path(compiler)
    if not configured or not requested:
        return
    if not (configured_exists and requested_exists):
        info(
            "compiler path comparison uses normalized spelling because one or both paths do not exist"
        )
        configured = normalize_path_spelling(configured)
        requested = normalize_path_spelling(requested)
    if configured != requested:
        info("existing build uses a different compiler; cleaning build directory")
        clean_build_dir(config)


def ensure_configured(
    config: ResolvedBuildConfig, compiler: Optional[str] = None
) -> int:
    clean_if_compiler_mismatch(config, compiler)
    if compiler or not (config["build_dir"] / CMAKE_CACHE_FILE_NAME).exists():
        return cmake_configure(config, compiler)
    return 0


def ensure_built(
    config: ResolvedBuildConfig, compiler: Optional[str] = None
) -> int:
    result = ensure_configured(config, compiler)
    if result != 0:
        return result
    return cmake_build(config)
