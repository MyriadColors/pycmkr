#!/usr/bin/env python3
"""Build orchestration helper for simple C/C++ CMake projects."""

import glob
import importlib.metadata
import json
import os
import shlex
import shutil
import subprocess
import sys
import sysconfig
from pathlib import Path
from typing import (
    Iterable,
    Literal,
    Mapping,
    Optional,
    Sequence,
    Tuple,
    TypedDict,
    TypeAlias,
    TypeVar,
)
from urllib.parse import urlsplit


DEFAULT_BUILD_DIR = Path("build")
DEFAULT_DEPENDENCY_FILE = Path("dependencies.cmake")
DEFAULT_DEPENDENCY_LOCAL_FUNCTION = "project_add_local_dependency"
DEFAULT_DEPENDENCY_FETCH_FUNCTION = "project_add_fetch_dependency"
DEFAULT_DEPENDENCY_CPM_FUNCTION = "project_add_cpm_dependency"
DEFAULT_PROJECT_NAME = "Project"
DEFAULT_PROJECT_LANGUAGES = ["C"]
DEFAULT_MIN_CMAKE = "3.20"
DEFAULT_C_STANDARD = "23"
DEFAULT_MAIN_TARGET = "main"
DEFAULT_MAIN_SOURCE = "main.c"
DEFAULT_CONFIG_FILE_NAME = "build_config.json"
DEFAULT_CMAKE_GENERATOR = "Ninja"
CMAKE_C_STANDARD_VAR = "CMAKE_C_STANDARD"
CMAKE_CXX_STANDARD_VAR = "CMAKE_CXX_STANDARD"
CMAKE_CACHE_FILE_NAME = "CMakeCache.txt"
CMAKE_C_COMPILER_PREFIX = "CMAKE_C_COMPILER:"
DEFAULT_EXECUTABLE_SUFFIX = ".exe"
WINDOWS_BUILD_CONFIG_DIRS = ("Debug", "Release", "RelWithDebInfo", "MinSizeRel")

CPM_VERSION = "0.43.2"
CPM_URL = (
    "https://github.com/cpm-cmake/CPM.cmake/releases/download/"
    f"v{CPM_VERSION}/CPM.cmake"
)
CPM_SHA256 = "49a3bef91ceb65bb66d57255e12d1ffd22abc2f6408fa9fe4534c544a2f232aa"
CPM_BOOTSTRAP_MARKER = "# pycmkr: lazy CPM bootstrap"

# The bootstrap runs inside the generated CPM helper, so a project that never
# calls it never touches the network. CPM keeps its durable state in
# CACHE INTERNAL variables, which makes a function-scope include() safe.
CPM_BOOTSTRAP_LINES: tuple[str, ...] = (
    f"  {CPM_BOOTSTRAP_MARKER}",
    "  if(NOT COMMAND CPMAddPackage)",
    "    if(NOT CPM_URL)",
    f'      set(CPM_URL "{CPM_URL}")',
    "    endif()",
    "    if(NOT CPM_SHA256)",
    f'      set(CPM_SHA256 "{CPM_SHA256}")',
    "    endif()",
    "    if(NOT CPM_SOURCE_LOCATION)",
    '      set(CPM_SOURCE_LOCATION "${CMAKE_CURRENT_LIST_DIR}/cmake/CPM.cmake")',
    '      if(NOT EXISTS "${CPM_SOURCE_LOCATION}")',
    "        if(DEFINED ENV{XDG_CACHE_HOME})",
    '          set(_cpm_cache "$ENV{XDG_CACHE_HOME}/CPM")',
    "        elseif(DEFINED ENV{HOME})",
    '          set(_cpm_cache "$ENV{HOME}/.cache/CPM")',
    "        elseif(DEFINED ENV{USERPROFILE})",
    '          set(_cpm_cache "$ENV{USERPROFILE}/.cache/CPM")',
    "        else()",
    '          set(_cpm_cache "${CMAKE_BINARY_DIR}/_cpm_cache")',
    "        endif()",
    '        file(MAKE_DIRECTORY "${_cpm_cache}")',
    '        set(CPM_SOURCE_LOCATION "${_cpm_cache}/CPM.cmake")',
    '        if(EXISTS "${CPM_SOURCE_LOCATION}")',
    '          file(SHA256 "${CPM_SOURCE_LOCATION}" _cpm_cached)',
    '          if(NOT _cpm_cached STREQUAL "${CPM_SHA256}")',
    '            file(REMOVE "${CPM_SOURCE_LOCATION}")',
    "          endif()",
    "        endif()",
    "      endif()",
    "    endif()",
    '    if(NOT EXISTS "${CPM_SOURCE_LOCATION}")',
    '      # A manual hash check keeps the partial download removable;',
    "      # file(DOWNLOAD EXPECTED_HASH) aborts before cleanup can run.",
    '      set(_cpm_download "${CPM_SOURCE_LOCATION}.download")',
    '      file(REMOVE "${_cpm_download}")',
    '      file(DOWNLOAD "${CPM_URL}" "${_cpm_download}" TLS_VERIFY ON STATUS _cpm_status)',
    "      list(GET _cpm_status 0 _cpm_code)",
    "      if(_cpm_code EQUAL 0)",
    '        file(SHA256 "${_cpm_download}" _cpm_download_hash)',
    '        if(NOT _cpm_download_hash STREQUAL "${CPM_SHA256}")',
    "          set(_cpm_code 1)",
    '          message(STATUS "CPM.cmake checksum mismatch for ${CPM_URL}")',
    "        endif()",
    "      endif()",
    "      if(NOT _cpm_code EQUAL 0)",
    '        file(REMOVE "${_cpm_download}")',
    '        message(FATAL_ERROR "Failed to fetch CPM.cmake (${CPM_URL}). "',
    '          "Offline or blocked? Vendor it at cmake/CPM.cmake or pass "',
    '          "-DCPM_SOURCE_LOCATION=<path>.")',
    "      endif()",
    '      file(RENAME "${_cpm_download}" "${CPM_SOURCE_LOCATION}")',
    "    endif()",
    '    include("${CPM_SOURCE_LOCATION}")',
    "  endif()",
)
CPM_BOOTSTRAP_TEXT = "\n".join(CPM_BOOTSTRAP_LINES) + "\n"

# Exact text of the eager bootstrap emitted before the lazy redesign. It only
# exists so `pycmkr cpm` can recognise and upgrade old projects; it is never
# rendered. The release URL is wrapped across two literals to keep an
# "unpinned URL was emitted" search over src/ meaningful.
LEGACY_CPM_BOOTSTRAP_LINES: tuple[str, ...] = (
    'set(CPM_SOURCE_LOCATION "${CMAKE_CURRENT_LIST_DIR}/cmake/CPM.cmake")',
    'if(NOT EXISTS "${CPM_SOURCE_LOCATION}")',
    '  set(CPM_SOURCE_LOCATION "$ENV{HOME}/.cache/CPM/CPM.cmake")',
    "endif()",
    'if(NOT EXISTS "${CPM_SOURCE_LOCATION}")',
    "  file(DOWNLOAD https://github.com/cpm-cmake/CPM.cmake/releases/latest"
    "/download/CPM.cmake",
    '       "${CPM_SOURCE_LOCATION}")',
    "endif()",
    'include("${CPM_SOURCE_LOCATION}")',
    "",
)
LEGACY_CPM_BOOTSTRAP_TEXT = "\n".join(LEGACY_CPM_BOOTSTRAP_LINES) + "\n"

# Type variable for generic type aliases
T = TypeVar("T")


def is_windows() -> bool:
    return os.name == "nt"


def is_macos() -> bool:
    return sys.platform == "darwin"


def is_linux() -> bool:
    return sys.platform.startswith("linux")


def exe_suffix() -> str:
    suffix = sysconfig.get_config_var("EXE_SUFFIX")
    if suffix:
        return suffix
    return DEFAULT_EXECUTABLE_SUFFIX if is_windows() else ""


def exe_name(target: str) -> str:
    suffix = exe_suffix()
    return f"{target}{suffix}" if suffix else target


class ProjectTestTarget(TypedDict):
    name: str
    sources: list[str]


class DependencyConfig(TypedDict, total=False):
    git_url: str
    git_tag: str
    type: str
    include_dirs: list[str]
    sources: list[str]
    compile_options: list[str]
    definitions: list[str]
    binary_urls: dict[str, str]
    binary_url: str
    include_url: str
    include_subdir: str


class ProjectConfig(TypedDict):
    name: str
    languages: list[str]
    min_cmake: str
    c_standard: Optional[str]
    cxx_standard: Optional[str]
    main_target: str
    main_sources: list[str]
    test_targets: list[ProjectTestTarget]
    dependencies: dict[str, DependencyConfig]
    include_dirs: list[str]
    definitions: list[str]
    compile_options: list[str]
    link_libraries: list[str]
    extra_cmake_lines: list[str]


class ProjectConfigOverrides(TypedDict, total=False):
    name: str
    languages: list[str]
    min_cmake: str
    c_standard: Optional[str]
    cxx_standard: Optional[str]
    main_target: str
    main_sources: list[str]
    test_targets: list[ProjectTestTarget]
    dependencies: dict[str, DependencyConfig]
    include_dirs: list[str]
    definitions: list[str]
    compile_options: list[str]
    link_libraries: list[str]
    extra_cmake_lines: list[str]


class BuildConfig(TypedDict):
    build_dir: Path
    default_test_target: Optional[str]
    test_targets: list[str]
    dependency_file: Path
    dependency_local_function: str
    dependency_fetch_function: str
    dependency_cpm_function: str
    project: Optional[ProjectConfigOverrides]
    project_root: Optional[Path]
    build_dir_resolved: Optional[Path]
    dependency_file_resolved: Optional[Path]
    dependency_file_cmake: Optional[Path]
    dependency_file_cmake_abs: bool
    config_path: Optional[Path]


class WriteConfig(TypedDict):
    build_dir: Path
    default_test_target: Optional[str]
    test_targets: list[str]
    dependency_file: Path
    dependency_local_function: str
    dependency_fetch_function: str
    dependency_cpm_function: str
    project: ProjectConfig


class ResolvedBuildConfig(TypedDict):
    project_root: Path
    build_dir: Path
    default_test_target: Optional[str]
    test_targets: list[str]
    dependency_file: Path
    dependency_file_cmake: Path
    dependency_file_cmake_abs: bool
    dependency_local_function: str
    dependency_fetch_function: str
    dependency_cpm_function: str
    project: ProjectConfig


ValidationResult: TypeAlias = tuple[int, Optional[T]]
StringValidationResult: TypeAlias = tuple[int, Optional[str]]
ListValidationResult: TypeAlias = tuple[int, Optional[list[str]]]
ProjectValidationResult: TypeAlias = tuple[int, ProjectConfigOverrides]
TestTargetValidationResult: TypeAlias = tuple[int, Optional[ProjectTestTarget]]
PathLike: TypeAlias = Path | str
OptionalPathLike: TypeAlias = PathLike | None


class BuildConfigManager:
    def __init__(
        self,
        build_dir: Path = DEFAULT_BUILD_DIR,
        default_test_target: Optional[str] = None,
        test_targets: Optional[list[str]] = None,
        dependency_file: Path = DEFAULT_DEPENDENCY_FILE,
        dependency_local_function: str = DEFAULT_DEPENDENCY_LOCAL_FUNCTION,
        dependency_fetch_function: str = DEFAULT_DEPENDENCY_FETCH_FUNCTION,
        dependency_cpm_function: str = DEFAULT_DEPENDENCY_CPM_FUNCTION,
        project: Optional[ProjectConfigOverrides] = None,
        project_root: Optional[Path] = None,
        build_dir_resolved: Optional[Path] = None,
        dependency_file_resolved: Optional[Path] = None,
        dependency_file_cmake: Optional[Path] = None,
        dependency_file_cmake_abs: bool = False,
        config_path: Optional[Path] = None,
    ):
        self._build_dir = build_dir
        self._default_test_target = default_test_target
        self._test_targets = test_targets if test_targets is not None else []
        self._dependency_file = dependency_file
        self._dependency_local_function = dependency_local_function
        self._dependency_fetch_function = dependency_fetch_function
        self._dependency_cpm_function = dependency_cpm_function
        self._project: ProjectConfigOverrides = project if project is not None else {}
        self._project_root = project_root
        self._build_dir_resolved = build_dir_resolved
        self._dependency_file_resolved = dependency_file_resolved
        self._dependency_file_cmake = dependency_file_cmake
        self._dependency_file_cmake_abs = dependency_file_cmake_abs
        self._config_path = config_path

    @property
    def build_dir(self) -> Path:
        return self._build_dir

    @property
    def default_test_target(self) -> Optional[str]:
        return self._default_test_target

    @property
    def test_targets(self) -> list[str]:
        return self._test_targets

    @property
    def dependency_file(self) -> Path:
        return self._dependency_file

    @property
    def dependency_local_function(self) -> str:
        return self._dependency_local_function

    @property
    def dependency_fetch_function(self) -> str:
        return self._dependency_fetch_function

    @property
    def dependency_cpm_function(self) -> str:
        return self._dependency_cpm_function

    @property
    def project(self) -> ProjectConfigOverrides:
        return self._project

    @property
    def project_root(self) -> Optional[Path]:
        return self._project_root

    @property
    def build_dir_resolved(self) -> Optional[Path]:
        return self._build_dir_resolved

    @property
    def dependency_file_resolved(self) -> Optional[Path]:
        return self._dependency_file_resolved

    @property
    def dependency_file_cmake(self) -> Optional[Path]:
        return self._dependency_file_cmake

    @property
    def dependency_file_cmake_abs(self) -> bool:
        return self._dependency_file_cmake_abs

    @property
    def config_path(self) -> Optional[Path]:
        return self._config_path

    def set_build_dir(self, value: Path) -> None:
        self._build_dir = value

    def set_default_test_target(self, value: Optional[str]) -> None:
        self._default_test_target = value

    def set_test_targets(self, value: list[str]) -> None:
        self._test_targets = value

    def set_dependency_file(self, value: Path) -> None:
        self._dependency_file = value

    def set_dependency_local_function(self, value: str) -> None:
        self._dependency_local_function = value

    def set_dependency_fetch_function(self, value: str) -> None:
        self._dependency_fetch_function = value

    def set_dependency_cpm_function(self, value: str) -> None:
        self._dependency_cpm_function = value

    def set_project(self, value: ProjectConfigOverrides) -> None:
        self._project = value

    def set_project_root(self, value: Path) -> None:
        self._project_root = value

    def set_build_dir_resolved(self, value: Optional[Path]) -> None:
        self._build_dir_resolved = value

    def set_dependency_file_resolved(self, value: Optional[Path]) -> None:
        self._dependency_file_resolved = value

    def set_dependency_file_cmake(self, value: Optional[Path]) -> None:
        self._dependency_file_cmake = value

    def set_dependency_file_cmake_abs(self, value: bool) -> None:
        self._dependency_file_cmake_abs = value

    def set_config_path(self, value: Optional[Path]) -> None:
        self._config_path = value

    def to_dict(self) -> BuildConfig:
        data: BuildConfig = {
            "build_dir": self._build_dir,
            "default_test_target": self._default_test_target,
            "test_targets": self._test_targets,
            "dependency_file": self._dependency_file,
            "dependency_local_function": self._dependency_local_function,
            "dependency_fetch_function": self._dependency_fetch_function,
            "dependency_cpm_function": self._dependency_cpm_function,
            "project": self._project,
            "project_root": self._project_root,
            "build_dir_resolved": self._build_dir_resolved,
            "dependency_file_resolved": self._dependency_file_resolved,
            "dependency_file_cmake": self._dependency_file_cmake,
            "dependency_file_cmake_abs": self._dependency_file_cmake_abs,
            "config_path": self._config_path,
        }
        return data

    @classmethod
    def from_dict(cls, config: BuildConfig) -> "BuildConfigManager":
        return cls(
            build_dir=config["build_dir"],
            default_test_target=config["default_test_target"],
            test_targets=config["test_targets"],
            dependency_file=config["dependency_file"],
            dependency_local_function=config["dependency_local_function"],
            dependency_fetch_function=config["dependency_fetch_function"],
            dependency_cpm_function=config["dependency_cpm_function"],
            project=config["project"],
            project_root=config["project_root"],
            build_dir_resolved=config["build_dir_resolved"],
            dependency_file_resolved=config["dependency_file_resolved"],
            dependency_file_cmake=config["dependency_file_cmake"],
            dependency_file_cmake_abs=config["dependency_file_cmake_abs"],
            config_path=config["config_path"],
        )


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
    except OSError as exc:
        error(f"failed to run {cmd[0]}: {exc}")
        return 1
    return 0


def _normalize_path_spelling(path: PathLike) -> str:
    return os.path.normcase(os.path.normpath(str(path)))


def _resolve_path(path: PathLike) -> Path:
    try:
        return Path(path).resolve()
    except OSError:
        return Path(path).absolute()


def _expand_and_normalize(path: PathLike, base_dir: Path) -> Tuple[Path, bool]:
    candidate = Path(path).expanduser()
    if candidate.is_absolute():
        return candidate, True
    return base_dir / candidate, False


def _realpath_with_missing(path: PathLike) -> Path:
    path = Path(path)
    missing_parts: list[str] = []
    current = path
    while not current.exists():
        missing_parts.append(current.name)
        parent = current.parent
        if parent == current:
            break
        current = parent
    real_parent = _resolve_path(current)
    for name in reversed(missing_parts):
        real_parent = real_parent / name
    return real_parent


def _path_is_within(child: Path, parent: Path) -> bool:
    try:
        child.relative_to(parent)
        return True
    except ValueError:
        return False


def _cmake_path(path: Path) -> str:
    return path.as_posix()


# Project configuration manager
config_manager = BuildConfigManager()


def _sanitize_project_name(name: str) -> str:
    cleaned = "".join(
        char if char.isascii() and (char.isalnum() or char == "_") else "_"
        for char in name.strip()
    )
    return cleaned or DEFAULT_PROJECT_NAME


def _default_project_config() -> ProjectConfig:
    return {
        "name": DEFAULT_PROJECT_NAME,
        "languages": list(DEFAULT_PROJECT_LANGUAGES),
        "min_cmake": DEFAULT_MIN_CMAKE,
        "c_standard": DEFAULT_C_STANDARD,
        "cxx_standard": None,
        "main_target": DEFAULT_MAIN_TARGET,
        "main_sources": [DEFAULT_MAIN_SOURCE],
        "test_targets": [],
        "dependencies": {},
        "include_dirs": [],
        "definitions": [],
        "compile_options": [],
        "link_libraries": [],
        "extra_cmake_lines": [],
    }


def _resolve_project_config(
    config_manager: Optional[BuildConfigManager] = None,
) -> ProjectConfig:
    manager = (
        config_manager if config_manager is not None else globals()["config_manager"]
    )
    defaults = _default_project_config()
    project = manager.project
    merged: ProjectConfig = {
        "name": project.get("name", defaults["name"]),
        "languages": project.get("languages", defaults["languages"]),
        "min_cmake": project.get("min_cmake", defaults["min_cmake"]),
        "c_standard": project.get("c_standard", defaults["c_standard"]),
        "cxx_standard": project.get("cxx_standard", defaults["cxx_standard"]),
        "main_target": project.get("main_target", defaults["main_target"]),
        "main_sources": project.get("main_sources", defaults["main_sources"]),
        "test_targets": project.get("test_targets", defaults["test_targets"]),
        "dependencies": project.get("dependencies", defaults["dependencies"]),
        "include_dirs": project.get("include_dirs", defaults["include_dirs"]),
        "definitions": project.get("definitions", defaults["definitions"]),
        "compile_options": project.get("compile_options", defaults["compile_options"]),
        "link_libraries": project.get("link_libraries", defaults["link_libraries"]),
        "extra_cmake_lines": project.get(
            "extra_cmake_lines", defaults["extra_cmake_lines"]
        ),
    }
    if not project.get("name"):
        merged["name"] = _sanitize_project_name(Path.cwd().name)
    else:
        merged["name"] = _sanitize_project_name(merged["name"])
    if not project.get("main_sources"):
        merged["main_sources"] = defaults["main_sources"]
    if not project.get("languages"):
        merged["languages"] = defaults["languages"]
    return merged


def _resolve_config(
    config_manager: Optional[BuildConfigManager] = None,
) -> ResolvedBuildConfig:
    manager = (
        config_manager if config_manager is not None else globals()["config_manager"]
    )
    project = _resolve_project_config(manager)
    if manager.project_root is None:
        raise RuntimeError("project root is not set; call _resolve_config_paths first")
    if manager.dependency_file_cmake is None:
        raise RuntimeError(
            "dependency file path is not set; call _resolve_config_paths first"
        )
    return {
        "project_root": manager.project_root,
        "build_dir": manager.build_dir_resolved or manager.build_dir,
        "default_test_target": manager.default_test_target,
        "test_targets": manager.test_targets,
        "dependency_file": manager.dependency_file_resolved or manager.dependency_file,
        "dependency_file_cmake": manager.dependency_file_cmake,
        "dependency_file_cmake_abs": manager.dependency_file_cmake_abs,
        "dependency_local_function": manager.dependency_local_function,
        "dependency_fetch_function": manager.dependency_fetch_function,
        "dependency_cpm_function": manager.dependency_cpm_function,
        "project": project,
    }


def _validate_non_empty_string(value: object, field_name: str) -> StringValidationResult:
    """Validate value is a non-empty string.

    Returns (0, stripped_string) if valid, (0, None) if value is None,
    or (1, None) if invalid with error message printed.
    Strips whitespace (Option A).
    """
    if value is None:
        return (0, None)
    if isinstance(value, str) and value.strip():
        return (0, value.strip())
    error(f"config {field_name} must be a non-empty string")
    return (1, None)


def _validate_string_list(
    value: object, field_name: str, allow_empty: bool = True
) -> ListValidationResult:
    """Validate value is a list of non-empty strings.

    Returns (0, list) if valid, (0, None) if value is None,
    or (1, None) if invalid. Does NOT strip strings (Option C).
    """
    if value is None:
        return (0, None)
    if not isinstance(value, list):
        error(f"config {field_name} must be a list of strings")
        return (1, None)
    normalized: list[str] = []
    for entry in value:
        if not isinstance(entry, str) or not entry.strip():
            error(f"config {field_name} must be a list of non-empty strings")
            return (1, None)
        normalized.append(entry)
    if not normalized and not allow_empty:
        error(f"config {field_name} must not be empty")
        return (1, None)
    return (0, normalized)


def _validate_standard(
    value: object, field_name: str, allow_none: bool = False
) -> StringValidationResult:
    """Validate C/C++ standard (string, int, or None).

    Converts int to string, strips whitespace (Option C - normalize standards).
    Returns (0, string) or (0, None) if valid, (1, None) if invalid.
    """
    if value is None:
        if allow_none:
            return (0, None)
        error(f"config {field_name} must be a string or integer")
        return (1, None)
    if isinstance(value, int):
        return (0, str(value))
    if isinstance(value, str) and value.strip():
        return (0, value.strip())
    error(f"config {field_name} must be a string or integer")
    return (1, None)


def _validate_optional_string(value: object, field_name: str) -> StringValidationResult:
    """Validate value is a string (may be empty).

    Returns (0, string) if valid, (0, None) if value is None,
    or (1, None) if invalid. Does NOT strip (Option C).
    """
    if value is None:
        return (0, None)
    if isinstance(value, str):
        return (0, value)
    error(f"config {field_name} must be a string")
    return (1, None)


def _cmake_token_problem(value: str) -> Optional[str]:
    """Return a problem description for values emitted into bare CMake positions."""
    for char in ('"', ";", "\n", "\r"):
        if char in value:
            return f"must not contain {char!r}"
    return None


def _validate_cmake_token(value: str, field_name: str) -> StringValidationResult:
    problem = _cmake_token_problem(value)
    if problem:
        error(f"config {field_name} {problem}")
        return (1, None)
    return (0, value)


_BARE_STRING_FIELDS: tuple[
    Literal["min_cmake", "c_standard", "cxx_standard", "main_target"], ...
] = ("min_cmake", "c_standard", "cxx_standard", "main_target")

_BARE_LIST_FIELDS: tuple[
    Literal[
        "languages",
        "main_sources",
        "include_dirs",
        "definitions",
        "compile_options",
        "link_libraries",
    ],
    ...,
] = (
    "languages",
    "main_sources",
    "include_dirs",
    "definitions",
    "compile_options",
    "link_libraries",
)

_ALLOWED_DEPENDENCY_TYPES = ("header", "static")


def _validate_renderable_values(project: Mapping[str, object]) -> int:
    """Reject values that would break CMake syntax when emitted without quotes."""
    for field in _BARE_STRING_FIELDS:
        value = project.get(field)
        if isinstance(value, str):
            result, _ = _validate_cmake_token(value, f"project.{field}")
            if result:
                return 1

    for field in _BARE_LIST_FIELDS:
        values = project.get(field)
        if not isinstance(values, list):
            continue
        for index, value in enumerate(values):
            if not isinstance(value, str):
                continue
            result, _ = _validate_cmake_token(value, f"project.{field}[{index}]")
            if result:
                return 1

    test_targets = project.get("test_targets")
    if isinstance(test_targets, list):
        for index, entry in enumerate(test_targets):
            if not isinstance(entry, dict):
                continue
            name = entry.get("name")
            if isinstance(name, str):
                result, _ = _validate_cmake_token(
                    name, f"project.test_targets[{index}].name"
                )
                if result:
                    return 1
            sources = entry.get("sources")
            if not isinstance(sources, list):
                continue
            for source_index, source in enumerate(sources):
                if not isinstance(source, str):
                    continue
                result, _ = _validate_cmake_token(
                    source, f"project.test_targets[{index}].sources[{source_index}]"
                )
                if result:
                    return 1

    extra_lines = project.get("extra_cmake_lines")
    if isinstance(extra_lines, list):
        for index, line in enumerate(extra_lines):
            if isinstance(line, str) and ("\n" in line or "\r" in line):
                error(
                    f"config project.extra_cmake_lines[{index}] must be a single line"
                )
                return 1

    return 0


def _validate_test_target(entry: object, index: int) -> TestTargetValidationResult:
    """Validate a single test target entry from config.

    Validates entry is dict with 'name' and 'sources' fields.
    Uses _validate_non_empty_string and _validate_string_list.
    Returns (0, test_target_dict) if valid, (1, None) if invalid.
    Error messages include index number.
    """
    if not isinstance(entry, dict):
        error("config project.test_targets entries must be objects")
        return (1, None)
    entry_dict: dict[str, object] = entry
    name = entry_dict.get("name")
    if not isinstance(name, str) or not name:
        error(f"config project.test_targets[{index}].name must be a non-empty string")
        return (1, None)
    sources = entry_dict.get("sources")
    if sources is None:
        error(f"config project.test_targets[{index}].sources is required")
        return (1, None)
    result, validated_sources = _validate_string_list(
        sources, f"project.test_targets[{index}].sources", allow_empty=False
    )
    if result or validated_sources is None:
        return (1, None)
    return (0, {"name": name, "sources": validated_sources})


def _validate_dependencies(
    dependencies: object,
) -> tuple[int, Optional[dict[str, DependencyConfig]]]:
    if dependencies is None:
        return (0, None)
    if not isinstance(dependencies, dict):
        error("config project.dependencies must be an object")
        return (1, None)

    dependencies_dict: dict[str, object] = dependencies
    normalized: dict[str, DependencyConfig] = {}
    for name, config in dependencies_dict.items():
        if not name:
            error("dependency name must be a non-empty string")
            return (1, None)
        if not isinstance(config, dict):
            error(f"dependency {name} config must be an object")
            return (1, None)

        config_dict: dict[str, object] = config
        dep_norm: DependencyConfig = {}

        # Strings
        for field in [
            "git_url",
            "git_tag",
            "type",
            "binary_url",
            "include_url",
            "include_subdir",
        ]:
            val = config_dict.get(field)
            res, valid = _validate_optional_string(val, f"dependencies.{name}.{field}")
            if res:
                return (1, None)
            if valid is not None:
                dep_norm[field] = valid

        # String lists
        for field in ["include_dirs", "sources", "compile_options", "definitions"]:
            val = config_dict.get(field)
            res, valid_list = _validate_string_list(
                val, f"dependencies.{name}.{field}"
            )
            if res:
                return (1, None)
            if valid_list is not None:
                dep_norm[field] = valid_list

        dep_type = dep_norm.get("type")
        if dep_type is not None and dep_type not in _ALLOWED_DEPENDENCY_TYPES:
            error(
                f"dependencies.{name}.type must be one of: "
                + ", ".join(_ALLOWED_DEPENDENCY_TYPES)
            )
            return (1, None)

        # Binary urls dict
        binary_urls = config_dict.get("binary_urls")
        if binary_urls is not None:
            if not isinstance(binary_urls, dict):
                error(f"dependencies.{name}.binary_urls must be an object")
                return (1, None)
            binary_urls_dict: dict[str, object] = binary_urls
            norm_urls: dict[str, str] = {}
            for key, url_value in binary_urls_dict.items():
                if not isinstance(url_value, str):
                    error(f"dependencies.{name}.binary_urls values must be strings")
                    return (1, None)
                norm_urls[key] = url_value
            dep_norm["binary_urls"] = norm_urls

        normalized[name] = dep_norm

    return (0, normalized)


def _apply_string_list_field(
    project: Mapping[str, object],
    normalized: ProjectConfigOverrides,
    key: str,
    field_name: str,
    allow_empty: bool = True,
) -> int:
    value = project.get(key)
    result, validated_list = _validate_string_list(
        value, field_name, allow_empty=allow_empty
    )
    if result:
        return 1
    if validated_list is not None:
        normalized[key] = validated_list
    return 0


def _apply_optional_string_list_field(
    project: Mapping[str, object],
    normalized: ProjectConfigOverrides,
    key: str,
    field_name: str,
) -> int:
    value = project.get(key)
    if value is None:
        return 0
    if not isinstance(value, list):
        error(f"config {field_name} must be a list of strings")
        return 1
    normalized_list: list[str] = []
    for entry in value:
        result, validated = _validate_optional_string(entry, field_name)
        if result:
            return 1
        if validated is not None:
            normalized_list.append(validated)
    normalized[key] = normalized_list
    return 0


def _apply_build_level_config(
    data: Mapping[str, object], manager: BuildConfigManager
) -> int:
    """Validate and apply top-level build configuration fields.

    Handles: build_dir, default_test_target, test_targets,
             dependency_file, dependency_local_function,
             dependency_fetch_function, deprecated main_target.

    Returns 0 on success, 1 on validation error.
    """
    if "main_target" in data:
        project = data.get("project")
        if isinstance(project, dict) and "main_target" in project:
            error(
                "config has both main_target and project.main_target; "
                "keep only project.main_target"
            )
            return 1
        error("config main_target is not supported; use project.main_target")
        return 1

    build_dir = data.get("build_dir")
    result, validated = _validate_non_empty_string(build_dir, "build_dir")
    if result:
        return 1
    if validated is not None:
        manager.set_build_dir(Path(validated))

    test_target = data.get("default_test_target")
    result, validated = _validate_non_empty_string(test_target, "default_test_target")
    if result:
        return 1
    if validated is not None:
        manager.set_default_test_target(validated)

    test_targets = data.get("test_targets")
    result, validated_list = _validate_string_list(test_targets, "test_targets")
    if result:
        return 1
    if validated_list is not None:
        manager.set_test_targets(validated_list)

    dependency_file = data.get("dependency_file")
    result, validated = _validate_non_empty_string(dependency_file, "dependency_file")
    if result:
        return 1
    if validated is not None:
        manager.set_dependency_file(Path(validated))

    local_fn = data.get("dependency_local_function")
    result, validated = _validate_non_empty_string(
        local_fn, "dependency_local_function"
    )
    if result:
        return 1
    if validated is not None:
        manager.set_dependency_local_function(validated)

    fetch_fn = data.get("dependency_fetch_function")
    result, validated = _validate_non_empty_string(
        fetch_fn, "dependency_fetch_function"
    )
    if result:
        return 1
    if validated is not None:
        manager.set_dependency_fetch_function(validated)

    cpm_fn = data.get("dependency_cpm_function")
    result, validated = _validate_non_empty_string(
        cpm_fn, "dependency_cpm_function"
    )
    if result:
        return 1
    if validated is not None:
        manager.set_dependency_cpm_function(validated)

    return 0


def _validate_and_normalize_project(
    project: Mapping[str, object],
) -> ProjectValidationResult:
    """Validate and normalize project configuration.

    Validates all project fields using helper functions.
    Returns (0, normalized_dict) on success, (1, {}) on error.
    """
    normalized: ProjectConfigOverrides = {}

    name = project.get("name")
    result, validated = _validate_non_empty_string(name, "project.name")
    if result:
        return (1, {})
    if validated is not None:
        normalized["name"] = validated

    languages = project.get("languages")
    result, validated_list = _validate_string_list(
        languages, "project.languages", allow_empty=False
    )
    if result:
        return (1, {})
    if validated_list is not None:
        normalized["languages"] = validated_list

    min_cmake = project.get("min_cmake")
    if min_cmake is not None:
        result, validated = _validate_standard(
            min_cmake, "project.min_cmake", allow_none=False
        )
        if result or validated is None:
            return (1, {})
        normalized["min_cmake"] = validated

    c_standard = project.get("c_standard")
    if "c_standard" in project:
        result, validated = _validate_standard(
            c_standard, "project.c_standard", allow_none=True
        )
        if result:
            return (1, {})
        normalized["c_standard"] = validated

    cxx_standard = project.get("cxx_standard")
    if "cxx_standard" in project:
        result, validated = _validate_standard(
            cxx_standard, "project.cxx_standard", allow_none=True
        )
        if result:
            return (1, {})
        normalized["cxx_standard"] = validated

    main_target = project.get("main_target")
    result, validated = _validate_non_empty_string(main_target, "project.main_target")
    if result:
        return (1, {})
    if validated is not None:
        normalized["main_target"] = validated

    result = _apply_string_list_field(
        project,
        normalized,
        "main_sources",
        "project.main_sources",
        allow_empty=False,
    )
    if result:
        return (1, {})

    test_targets = project.get("test_targets")
    if test_targets is not None:
        if not isinstance(test_targets, list):
            error("config project.test_targets must be a list of objects")
            return (1, {})
        normalized_tests: list[ProjectTestTarget] = []
        for index, entry in enumerate(test_targets):
            result, validated_target = _validate_test_target(entry, index)
            if result or validated_target is None:
                return (1, {})
            normalized_tests.append(validated_target)
        normalized["test_targets"] = normalized_tests

    result, validated_dependencies = _validate_dependencies(project.get("dependencies"))
    if result:
        return (1, {})
    if validated_dependencies is not None:
        normalized["dependencies"] = validated_dependencies

    result = _apply_string_list_field(
        project, normalized, "include_dirs", "project.include_dirs"
    )
    if result:
        return (1, {})

    result = _apply_string_list_field(
        project, normalized, "definitions", "project.definitions"
    )
    if result:
        return (1, {})

    result = _apply_string_list_field(
        project, normalized, "compile_options", "project.compile_options"
    )
    if result:
        return (1, {})

    result = _apply_string_list_field(
        project, normalized, "link_libraries", "project.link_libraries"
    )
    if result:
        return (1, {})

    result = _apply_optional_string_list_field(
        project, normalized, "extra_cmake_lines", "project.extra_cmake_lines"
    )
    if result:
        return (1, {})

    if _validate_renderable_values(normalized):
        return (1, {})

    return (0, normalized)


def _apply_config_file(path: Path) -> int:
    """Load and validate a JSON config file into config_manager."""
    manager = globals()["config_manager"]
    try:
        contents = path.read_text(encoding="utf-8")
    except OSError as exc:
        error(f"failed to read config file {path}: {exc}")
        return 1
    try:
        data: object = json.loads(contents)
    except json.JSONDecodeError as exc:
        error(f"invalid JSON in {path}: {exc}")
        return 1
    if not isinstance(data, dict):
        error(f"config file {path} must contain a JSON object")
        return 1

    data_dict: dict[str, object] = data
    result = _apply_build_level_config(data_dict, manager)
    if result:
        return 1

    project = data_dict.get("project")
    if project is not None:
        if not isinstance(project, dict):
            error(f"config file {path} project must be an object")
            return 1
        result, normalized = _validate_and_normalize_project(project)
        if result:
            return 1
        current = manager.project.copy()
        current.update(normalized)
        manager.set_project(current)

    return 0


def _apply_env_overrides() -> None:
    manager = globals()["config_manager"]
    build_dir_override = os.environ.get("BUILD_DIR")
    if build_dir_override:
        manager.set_build_dir(Path(build_dir_override))
    main_target_override = os.environ.get("MAIN_TARGET")
    if main_target_override:
        current = manager.project.copy()
        current["main_target"] = main_target_override
        manager.set_project(current)
    test_target_override = os.environ.get("TEST_TARGET")
    if test_target_override:
        manager.set_default_test_target(test_target_override)
    test_targets_override = os.environ.get("TEST_TARGETS")
    if test_targets_override:
        manager.set_test_targets(
            [
                entry.strip()
                for entry in test_targets_override.split(",")
                if entry.strip()
            ]
        )
    dependency_file_override = os.environ.get("DEPENDENCY_FILE")
    if dependency_file_override:
        manager.set_dependency_file(Path(dependency_file_override))
    local_fn_override = os.environ.get("DEPENDENCY_LOCAL_FUNCTION")
    if local_fn_override:
        manager.set_dependency_local_function(local_fn_override)
    fetch_fn_override = os.environ.get("DEPENDENCY_FETCH_FUNCTION")
    if fetch_fn_override:
        manager.set_dependency_fetch_function(fetch_fn_override)
    cpm_fn_override = os.environ.get("DEPENDENCY_CPM_FUNCTION")
    if cpm_fn_override:
        manager.set_dependency_cpm_function(cpm_fn_override)


def _discover_config_path(start_dir: Path, names: Sequence[str]) -> Optional[Path]:
    current = Path(start_dir).resolve()
    while True:
        for name in names:
            candidate = current / name
            if candidate.exists():
                return candidate
        if current.parent == current:
            break
        current = current.parent
    return None


def _resolve_project_root(config_path: OptionalPathLike) -> Path:
    if not config_path:
        return _realpath_with_missing(Path.cwd())
    config_path = Path(config_path)
    if not config_path.is_absolute():
        config_path = Path.cwd() / config_path
    return _realpath_with_missing(config_path.parent)


def _resolve_dependency_file(
    project_root: Path, dependency_file: PathLike
) -> Optional[Tuple[Path, Path, bool]]:
    candidate, cmake_is_abs = _expand_and_normalize(dependency_file, project_root)
    cmake_path = None

    project_root_real = _realpath_with_missing(project_root)
    candidate_real = _realpath_with_missing(candidate)
    if not _path_is_within(candidate_real, project_root_real):
        error(
            f"dependency_file must resolve within {project_root_real}; got {candidate}"
        )
        return None

    if cmake_is_abs:
        cmake_path = candidate_real
    else:
        cmake_path = candidate_real.relative_to(project_root_real)

    return candidate_real, cmake_path, cmake_is_abs


def _resolve_config_paths(
    project_root: Path, config_manager: Optional[BuildConfigManager] = None
) -> int:
    """Populate resolved paths for the current configuration."""
    manager = (
        config_manager if config_manager is not None else globals()["config_manager"]
    )
    manager.set_project_root(project_root)

    build_dir, _ = _expand_and_normalize(manager.build_dir, project_root)
    manager.set_build_dir_resolved(build_dir)

    resolved = _resolve_dependency_file(project_root, manager.dependency_file)
    if not resolved:
        return 1
    dependency_file, cmake_path, cmake_is_abs = resolved
    manager.set_dependency_file_resolved(dependency_file)
    manager.set_dependency_file_cmake(cmake_path)
    manager.set_dependency_file_cmake_abs(cmake_is_abs)
    return 0


def _config_for_write(
    project_override: Optional[ProjectConfigOverrides] = None,
    config_manager: Optional[BuildConfigManager] = None,
) -> WriteConfig:
    manager = (
        config_manager if config_manager is not None else globals()["config_manager"]
    )
    project = _resolve_project_config(manager)
    if project_override:
        project.update(project_override)
    return {
        "build_dir": manager.build_dir,
        "default_test_target": manager.default_test_target,
        "test_targets": manager.test_targets,
        "dependency_file": manager.dependency_file,
        "dependency_local_function": manager.dependency_local_function,
        "dependency_fetch_function": manager.dependency_fetch_function,
        "dependency_cpm_function": manager.dependency_cpm_function,
        "project": project,
    }


def build_dir() -> Path:
    manager = globals()["config_manager"]
    return manager.build_dir_resolved or manager.build_dir


def _is_dangerous_delete_target(path: PathLike) -> bool:
    resolved = _resolve_path(path)
    if resolved == Path(resolved.anchor):
        return True
    if resolved == _resolve_path(Path.home()):
        return True
    project_root = globals()["config_manager"].project_root
    if project_root:
        if resolved == _resolve_path(project_root):
            return True
    return False


def clean_build_dir() -> int:
    """Remove the build directory if it is safe to do so."""
    path = build_dir()
    project_root = globals()["config_manager"].project_root
    if not project_root:
        error("project root is not set; refusing to remove build dir")
        return 1
    resolved_path = _realpath_with_missing(path)
    resolved_root = _realpath_with_missing(project_root)
    if not _path_is_within(resolved_path, resolved_root):
        error(f"refusing to remove build dir outside project root: {path}")
        return 1
    if path.exists():
        if _is_dangerous_delete_target(path):
            error(f"refusing to remove unsafe build dir at {path}")
            return 1
        if not path.is_dir():
            error(f"build dir path is not a directory: {path}")
            return 1
        info(f"removing {path}")
        shutil.rmtree(path)
        return 0
    else:
        info(f"nothing to clean at {path}")
    return 0


# CMake/Ninja backend adapter.
def cmake_configure(compiler: Optional[str] = None) -> int:
    """Run CMake configure for the current project."""
    info("configuring build directory")
    env = None
    if compiler:
        info(f"using compiler {compiler}")
        env = os.environ.copy()
        env["CC"] = compiler
    generator = _cmake_generator()
    command = [
        "cmake",
        "-S",
        str(globals()["config_manager"].project_root or Path.cwd()),
        "-B",
        str(build_dir()),
    ]
    if generator:
        command.extend(["-G", generator])
    return run_cmd(command, env=env)


def cmake_build() -> int:
    """Build the default target."""
    info("building")
    return run_cmd(["cmake", "--build", str(build_dir())])


def cmake_build_target(target: str) -> int:
    """Build a specific target."""
    info(f"building target {target}")
    return run_cmd(["cmake", "--build", str(build_dir()), "--target", target])


# Runner helpers (backend-agnostic).
def _cmake_generator() -> Optional[str]:
    if is_windows():
        return DEFAULT_CMAKE_GENERATOR if shutil.which("ninja") else None
    return DEFAULT_CMAKE_GENERATOR


def _candidate_executable_paths(build_dir: Path, target: str) -> list[Path]:
    name = exe_name(target)
    candidates = [build_dir / name]
    if is_windows():
        candidates.extend(
            build_dir / config / name for config in WINDOWS_BUILD_CONFIG_DIRS
        )
    return candidates


def _find_executable_path(build_dir: Path, target: str) -> Optional[Path]:
    for candidate in _candidate_executable_paths(build_dir, target):
        if candidate.exists():
            return candidate
    return None


def _missing_executable_message(build_dir: Path, target: str) -> str:
    candidates = _candidate_executable_paths(build_dir, target)
    search = ", ".join(str(path) for path in candidates)
    return f"missing executable for target '{target}' (searched: {search})"


def run_executable(config: ResolvedBuildConfig, args: Sequence[str]) -> int:
    """Run the configured main executable."""
    target = config["project"]["main_target"]
    exe_path = _find_executable_path(config["build_dir"], target)
    if not exe_path:
        error(_missing_executable_message(config["build_dir"], target))
        return 1
    info(f"running {exe_path}")
    return run_cmd([str(exe_path), *args])


def run_tests(config: ResolvedBuildConfig, targets: Sequence[str]) -> int:
    """Build and run the configured test targets."""
    for target in targets:
        result = cmake_build_target(target)
        if result != 0:
            return result
        test_path = _find_executable_path(config["build_dir"], target)
        if not test_path:
            error(_missing_executable_message(config["build_dir"], target))
            return 1
        info(f"running {test_path}")
        result = run_cmd([str(test_path)])
        if result != 0:
            return result
    return 0


def _normalize_compiler_path(
    compiler: Optional[str],
) -> Tuple[Optional[str], bool]:
    """Resolve a compiler string to a normalized path and existence flag."""
    if not compiler:
        return None, False
    resolved = shutil.which(compiler) if os.sep not in compiler else compiler
    if not resolved:
        return _normalize_path_spelling(compiler), False
    if os.path.exists(resolved):
        return os.path.realpath(resolved), True
    return _normalize_path_spelling(resolved), False


def _read_configured_compiler() -> Tuple[Optional[str], bool]:
    """Read the configured compiler from the CMake cache, if present."""
    cache_path = build_dir() / CMAKE_CACHE_FILE_NAME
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


def _clean_if_compiler_mismatch(compiler: Optional[str]) -> None:
    """Clean the build directory when configured and requested compilers differ."""
    if not compiler or not build_dir().exists():
        return
    configured, configured_exists = _read_configured_compiler()
    requested, requested_exists = _normalize_compiler_path(compiler)
    if not configured or not requested:
        return
    if not (configured_exists and requested_exists):
        info(
            "compiler path comparison uses normalized spelling because one or both paths do not exist"
        )
        configured = _normalize_path_spelling(configured)
        requested = _normalize_path_spelling(requested)
    if configured != requested:
        info("existing build uses a different compiler; cleaning build directory")
        clean_build_dir()


def _append_cmake_list(lines: list[str], name: str, entries: Iterable[str]) -> None:
    lines.append(f"set({name}")
    for entry in entries:
        lines.append(f"  {entry}")
    lines.append(")")
    lines.append("")


def _render_cmakelists(
    project: ProjectConfig,
    dependency_file: Path,
    dependency_file_abs: bool,
    local_fn: str,
    fetch_fn: str,
    cpm_fn: str,
) -> str:
    lines: list[str] = []
    min_cmake = project["min_cmake"]
    name = project["name"]
    languages = project["languages"]
    lines.append(f"cmake_minimum_required(VERSION {min_cmake})")
    lines.append("")
    lines.append(f"project({name} LANGUAGES {' '.join(languages)})")
    lines.append("")

    if "C" in languages and project.get("c_standard"):
        lines.append(f"set({CMAKE_C_STANDARD_VAR} {project['c_standard']})")
    if "CXX" in languages and project.get("cxx_standard"):
        lines.append(f"set({CMAKE_CXX_STANDARD_VAR} {project['cxx_standard']})")
    if "C" in languages or "CXX" in languages:
        lines.append("")

    main_target = project["main_target"]
    main_sources = project["main_sources"]
    lines.append(f"add_executable({main_target}")
    for source in main_sources:
        lines.append(f"  {source}")
    lines.append(")")
    lines.append("")

    for test_target in project["test_targets"]:
        lines.append(f"add_executable({test_target['name']}")
        for source in test_target["sources"]:
            lines.append(f"  {source}")
        lines.append(")")
        lines.append("")

    target_names = [main_target] + [entry["name"] for entry in project["test_targets"]]
    _append_cmake_list(lines, "PROJECT_TARGETS", target_names)
    lines.append("# Dependency helpers")
    lines.append("set(PROJECT_DEP_TARGETS ${PROJECT_TARGETS})")
    lines.append("")
    lines.extend(
        [
            "function(project_link_dep_includes include_dirs)",
            "  if(NOT include_dirs)",
            "    return()",
            "  endif()",
            "  foreach(target_name IN LISTS PROJECT_DEP_TARGETS)",
            "    if(TARGET ${target_name})",
            "      target_include_directories(${target_name} PRIVATE ${include_dirs})",
            "    endif()",
            "  endforeach()",
            "endfunction()",
            "",
            "function(project_link_dep_libs libs)",
            "  if(NOT libs)",
            "    return()",
            "  endif()",
            "  foreach(target_name IN LISTS PROJECT_DEP_TARGETS)",
            "    if(TARGET ${target_name})",
            "      target_link_libraries(${target_name} PRIVATE ${libs})",
            "    endif()",
            "  endforeach()",
            "endfunction()",
            "",
            f"function({local_fn} name)",
            "  if(WIN32)",
            '    message(FATAL_ERROR "Local dependency lookup is Linux-only. Provide a git URL instead.")',
            "  endif()",
            "",
            '  string(MAKE_C_IDENTIFIER "${name}" dep_id)',
            "  find_package(PkgConfig QUIET)",
            "  if(PKG_CONFIG_FOUND)",
            "    pkg_check_modules(${dep_id} QUIET ${name})",
            "  endif()",
            "",
            "  if(${dep_id}_FOUND)",
            "    project_link_dep_includes(${${dep_id}_INCLUDE_DIRS})",
            "    project_link_dep_libs(${${dep_id}_LIBRARIES})",
            "    return()",
            "  endif()",
            "",
            "  set(env_lib_paths)",
            "  foreach(var_name IN ITEMS LIBRARY_PATH LD_LIBRARY_PATH)",
            '    if(DEFINED ENV{${var_name}} AND NOT "$ENV{${var_name}}" STREQUAL "")',
            '      string(REPLACE ":" ";" paths "$ENV{${var_name}}")',
            "      list(APPEND env_lib_paths ${paths})",
            "    endif()",
            "  endforeach()",
            "",
            "  if(env_lib_paths)",
            "    set(lib_paths ${env_lib_paths})",
            "  else()",
            "    set(lib_paths /usr/lib /usr/local/lib /usr/lib64 /usr/local/lib64 /opt/lib /opt/local/lib)",
            "    file(GLOB opt_lib_dirs LIST_DIRECTORIES true /opt/*/lib /opt/*/lib64)",
            "    list(APPEND lib_paths ${opt_lib_dirs})",
            "  endif()",
            "",
            "  set(env_include_paths)",
            "  foreach(var_name IN ITEMS CPATH C_INCLUDE_PATH CPLUS_INCLUDE_PATH)",
            '    if(DEFINED ENV{${var_name}} AND NOT "$ENV{${var_name}}" STREQUAL "")',
            '      string(REPLACE ":" ";" paths "$ENV{${var_name}}")',
            "      list(APPEND env_include_paths ${paths})",
            "    endif()",
            "  endforeach()",
            "",
            "  if(env_include_paths)",
            "    set(include_paths ${env_include_paths})",
            "  else()",
            "    set(include_paths /usr/include /usr/local/include /opt/include /opt/local/include)",
            "    file(GLOB opt_include_dirs LIST_DIRECTORIES true /opt/*/include)",
            "    list(APPEND include_paths ${opt_include_dirs})",
            "  endif()",
            "",
            '  set(header_candidates "${name}.h" "${name}/${name}.h")',
            "  find_library(${dep_id}_LIBRARY NAMES ${name} PATHS ${lib_paths})",
            "  find_path(${dep_id}_INCLUDE_DIR NAMES ${header_candidates} PATHS ${include_paths})",
            "",
            "  if(NOT (DEFINED ${dep_id}_INCLUDE_DIR AND ${dep_id}_INCLUDE_DIR))",
            "    foreach(base_path IN LISTS include_paths)",
            '      if(IS_DIRECTORY "${base_path}/${name}")',
            '        file(GLOB dep_headers "${base_path}/${name}/*.h")',
            "        if(dep_headers)",
            '          set(${dep_id}_INCLUDE_DIR "${base_path}")',
            "          break()",
            "        endif()",
            "      endif()",
            "    endforeach()",
            "  endif()",
            "",
            "  if(DEFINED ${dep_id}_LIBRARY AND ${dep_id}_LIBRARY)",
            "    project_link_dep_libs(${${dep_id}_LIBRARY})",
            "  endif()",
            "  if(DEFINED ${dep_id}_INCLUDE_DIR AND ${dep_id}_INCLUDE_DIR)",
            "    project_link_dep_includes(${${dep_id}_INCLUDE_DIR})",
            "  endif()",
            "",
            "  if(NOT (DEFINED ${dep_id}_LIBRARY AND ${dep_id}_LIBRARY)",
            "          AND NOT (DEFINED ${dep_id}_INCLUDE_DIR AND ${dep_id}_INCLUDE_DIR))",
            "    message(FATAL_ERROR \"Dependency '${name}' not found. Provide a git URL or check the name (e.g., 'ryalib' vs 'raylib').\")",
            "  endif()",
            "endfunction()",
            "",
            f"function({fetch_fn} name git_url [git_tag])",
            '  string(MAKE_C_IDENTIFIER "${name}" dep_id)',
            "  include(FetchContent)",
            '  if(DEFINED git_tag AND NOT "${git_tag}" STREQUAL "")',
            "    FetchContent_Declare(",
            "      ${dep_id}",
            "      GIT_REPOSITORY ${git_url}",
            "      GIT_TAG ${git_tag}",
            "    )",
            "  else()",
            "    FetchContent_Declare(",
            "      ${dep_id}",
            "      GIT_REPOSITORY ${git_url}",
            "      GIT_TAG HEAD",
            "    )",
            "  endif()",
            "  FetchContent_MakeAvailable(${dep_id})",
            "  if(TARGET ${name})",
            "    project_link_dep_libs(${name})",
            "  elseif(TARGET ${name}::${name})",
            "    project_link_dep_libs(${name}::${name})",
            "  else()",
            "    message(WARNING \"Fetched '${name}' but no CMake target named '${name}' or '${name}::${name}' was found; link it manually.\")",
            "  endif()",
            "endfunction()",
            "",
            "function(_cpm_path_is_noise file out_var)",
            "  set(noise FALSE)",
            "  foreach(segment IN ITEMS",
            '      "/examples/" "/tests/" "/test/" "/benchmarks/" "/docs/" "/samples/")',
            '    string(FIND "${file}" "${segment}" segment_index)',
            "    if(NOT segment_index EQUAL -1)",
            "      set(noise TRUE)",
            "      break()",
            "    endif()",
            "  endforeach()",
            "  set(${out_var} ${noise} PARENT_SCOPE)",
            "endfunction()",
            "",
            "function(_cpm_filter_noise_paths input_paths out_var)",
            '  set(result "")',
            "  foreach(path ${input_paths})",
            '    _cpm_path_is_noise("${path}" path_is_noise)',
            "    if(NOT path_is_noise)",
            '      list(APPEND result "${path}")',
            "    endif()",
            "  endforeach()",
            '  set(${out_var} "${result}" PARENT_SCOPE)',
            "endfunction()",
            "",
            "function(_cpm_detect_library_type lib_dir out_var)",
            "  set(found_sources FALSE)",
            "  file(GLOB_RECURSE source_files",
            '    "${lib_dir}/*.c" "${lib_dir}/*.cpp" "${lib_dir}/*.cc"',
            '    "${lib_dir}/*.cxx" "${lib_dir}/*.m" "${lib_dir}/*.mm"',
            "  )",
            '  _cpm_filter_noise_paths("${source_files}" library_sources)',
            "  if(library_sources)",
            "    set(found_sources TRUE)",
            "  endif()",
            "  set(${out_var} ${found_sources} PARENT_SCOPE)",
            "endfunction()",
            "",
            "function(_cpm_find_include_dirs lib_dir out_var)",
            "  set(candidates",
            '    "${lib_dir}/include"',
            '    "${lib_dir}/inc"',
            '    "${lib_dir}"',
            '    "${lib_dir}/headers"',
            "  )",
            '  set(result "")',
            "  foreach(candidate ${candidates})",
            '    if(EXISTS "${candidate}" AND IS_DIRECTORY "${candidate}")',
            '      file(GLOB header_files "${candidate}/*.h" "${candidate}/*.hpp")',
            "      if(header_files)",
            '        list(APPEND result "${candidate}")',
            "        break()",
            "      endif()",
            "    endif()",
            "  endforeach()",
            '  set(${out_var} "${result}" PARENT_SCOPE)',
            "endfunction()",
            "",
            "function(_cpm_find_source_files lib_dir patterns out_var)",
            '  set(result "")',
            "  foreach(pattern ${patterns})",
            '    file(GLOB_RECURSE files "${lib_dir}/${pattern}")',
            "    if(files)",
            "      list(APPEND result ${files})",
            "    endif()",
            "  endforeach()",
            '  _cpm_filter_noise_paths("${result}" filtered_sources)',
            '  set(${out_var} "${filtered_sources}" PARENT_SCOPE)',
            "endfunction()",
            "",
            f"function({cpm_fn} name git_url)",
            *CPM_BOOTSTRAP_LINES,
            "  cmake_parse_arguments(",
            "    ARG",
            '    ""',
            '    "GIT_TAG;TYPE"',
            '    "INCLUDE_DIRS;SOURCES;COMPILE_OPTIONS;DEFINITIONS"',
            "    ${ARGN}",
            "  )",
            "",
            "  if(NOT ARG_GIT_TAG)",
            '    set(ARG_GIT_TAG "HEAD")',
            "  endif()",
            "",
            "  CPMAddPackage(",
            "    NAME ${name}",
            "    GIT_REPOSITORY ${git_url}",
            "    GIT_TAG ${ARG_GIT_TAG}",
            "    DOWNLOAD_ONLY YES",
            "  )",
            "",
            '  if(NOT ${name}_ADDED)',
            "    if(TARGET ${name})",
            "      project_link_dep_libs(${name})",
            "    endif()",
            "    return()",
            "  endif()",
            "",
            '  set(cpm_source_dir "${${name}_SOURCE_DIR}")',
            "",
            "  # pycmkr: examples/tests/benchmarks/docs/samples are skipped when",
            "  # detecting the library type and sources; pass TYPE or SOURCES to override.",
            "  if(NOT ARG_TYPE)",
            '    _cpm_detect_library_type("${cpm_source_dir}" has_sources)',
            "    if(has_sources)",
            '      set(ARG_TYPE "static")',
            "    else()",
            '      set(ARG_TYPE "header")',
            "    endif()",
            "  endif()",
            "",
            "  if(NOT ARG_INCLUDE_DIRS)",
            '    _cpm_find_include_dirs("${cpm_source_dir}" ARG_INCLUDE_DIRS)',
            "  endif()",
            "",
            '  if(ARG_TYPE STREQUAL "header")',
            "    add_library(${name} INTERFACE IMPORTED GLOBAL)",
            "    if(ARG_INCLUDE_DIRS)",
            "      target_include_directories(${name} INTERFACE ${ARG_INCLUDE_DIRS})",
            "    endif()",
            '  elseif(ARG_TYPE STREQUAL "static")',
            "    if(NOT ARG_SOURCES)",
            '      set(ARG_SOURCES "*.c" "*.cpp" "*.cc" "src/*.c" "src/*.cpp" "src/*.cc")',
            "    endif()",
            '    _cpm_find_source_files("${cpm_source_dir}" "${ARG_SOURCES}" detected_sources)',
            "    if(NOT detected_sources)",
            '      message(WARNING "No sources found for static library ${name} in ${cpm_source_dir}")',
            "    endif()",
            "    add_library(${name} STATIC ${detected_sources})",
            "    if(ARG_INCLUDE_DIRS)",
            "      target_include_directories(${name} PUBLIC ${ARG_INCLUDE_DIRS})",
            "    endif()",
            "  endif()",
            "",
            "  if(ARG_COMPILE_OPTIONS AND TARGET ${name})",
            "    target_compile_options(${name} PRIVATE ${ARG_COMPILE_OPTIONS})",
            "  endif()",
            "",
            "  if(ARG_DEFINITIONS AND TARGET ${name})",
            "    target_compile_definitions(${name} PRIVATE ${ARG_DEFINITIONS})",
            "  endif()",
            "",
            "  if(TARGET ${name})",
            "    project_link_dep_libs(${name})",
            "  endif()",
            "endfunction()",
            "",
        ]
    )

    dependencies = project.get("dependencies", {})
    if dependencies:
        lines.append("# Dependencies from config")
        for dep_name, dep_config in dependencies.items():
            git_url = dep_config.get("git_url")
            if not git_url:
                continue

            cmd = [
                f'{cpm_fn}("{_cmake_escape(dep_name)}" "{_cmake_escape(git_url)}"'
            ]

            git_tag = dep_config.get("git_tag")
            if git_tag is not None:
                cmd.append(f'GIT_TAG "{_cmake_escape(git_tag)}"')

            lib_type = dep_config.get("type")
            if lib_type is not None:
                cmd.append(f'TYPE "{_cmake_escape(lib_type)}"')

            include_dirs = dep_config.get("include_dirs")
            if include_dirs is not None:
                dirs = ";".join(_cmake_escape(entry) for entry in include_dirs)
                cmd.append(f'INCLUDE_DIRS "{dirs}"')

            sources = dep_config.get("sources")
            if sources is not None:
                srcs = ";".join(_cmake_escape(entry) for entry in sources)
                cmd.append(f'SOURCES "{srcs}"')

            compile_options = dep_config.get("compile_options")
            if compile_options is not None:
                opts = ";".join(_cmake_escape(entry) for entry in compile_options)
                cmd.append(f'COMPILE_OPTIONS "{opts}"')

            definitions = dep_config.get("definitions")
            if definitions is not None:
                defs = ";".join(_cmake_escape(entry) for entry in definitions)
                cmd.append(f'DEFINITIONS "{defs}"')

            lines.append(" ".join(cmd) + ")")
        lines.append("")

    if dependency_file_abs:
        include_path = _cmake_path(dependency_file)
        lines.append(f'include("{include_path}" OPTIONAL)')
    else:
        include_path = _cmake_path(dependency_file)
        lines.append(f'include("${{CMAKE_SOURCE_DIR}}/{include_path}" OPTIONAL)')
    lines.append("")

    include_dirs = project.get("include_dirs") or []
    definitions = project.get("definitions") or []
    compile_options = project.get("compile_options") or []
    link_libraries = project.get("link_libraries") or []

    if include_dirs:
        _append_cmake_list(lines, "PROJECT_INCLUDE_DIRS", include_dirs)
    if definitions:
        _append_cmake_list(lines, "PROJECT_DEFINITIONS", definitions)
    if compile_options:
        _append_cmake_list(lines, "PROJECT_COMPILE_OPTIONS", compile_options)
    if link_libraries:
        _append_cmake_list(lines, "PROJECT_LINK_LIBRARIES", link_libraries)

    if include_dirs or definitions or compile_options or link_libraries:
        lines.extend(
            [
                "foreach(target_name IN LISTS PROJECT_TARGETS)",
                "  if(TARGET ${target_name})",
            ]
        )
        if include_dirs:
            lines.append(
                "    target_include_directories(${target_name} PRIVATE ${PROJECT_INCLUDE_DIRS})"
            )
        if definitions:
            lines.append(
                "    target_compile_definitions(${target_name} PRIVATE ${PROJECT_DEFINITIONS})"
            )
        if compile_options:
            lines.append(
                "    target_compile_options(${target_name} PRIVATE ${PROJECT_COMPILE_OPTIONS})"
            )
        if link_libraries:
            lines.append(
                "    target_link_libraries(${target_name} PRIVATE ${PROJECT_LINK_LIBRARIES})"
            )
        lines.extend(
            [
                "  endif()",
                "endforeach()",
                "",
            ]
        )

    for extra_line in project.get("extra_cmake_lines") or []:
        lines.append(extra_line)

    return "\n".join(lines).rstrip() + "\n"


def _render_main_source(project: ProjectConfig, path: Path) -> str:
    name = project.get("name", DEFAULT_PROJECT_NAME).replace('"', '\\"')
    suffix = path.suffix.lower()
    if suffix in {".cpp", ".cc", ".cxx", ".c++"}:
        return (
            "#include <iostream>\n\n"
            "int main() {\n"
            f'  std::cout << "Hello from {name}." << std::endl;\n'
            "  return 0;\n"
            "}\n"
        )
    return (
        "#include <stdio.h>\n\n"
        "int main(void) {\n"
        f'  puts("Hello from {name}.");\n'
        "  return 0;\n"
        "}\n"
    )


def _write_text_file(path: Path, contents: str) -> int:
    """Write UTF-8 text to a file, creating parent dirs as needed."""
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(contents, encoding="utf-8")
    except OSError as exc:
        error(f"failed to write {path}: {exc}")
        return 1
    return 0


def _write_default_build_config(path: Path, config: WriteConfig) -> int:
    data: dict[str, object] = {
        "build_dir": str(config["build_dir"]),
        "dependency_file": str(config["dependency_file"]),
        "dependency_local_function": config["dependency_local_function"],
        "dependency_fetch_function": config["dependency_fetch_function"],
        "dependency_cpm_function": config["dependency_cpm_function"],
        "project": config["project"],
    }
    default_test_target = config["default_test_target"]
    if default_test_target:
        data["default_test_target"] = default_test_target
    test_targets = config["test_targets"]
    if test_targets:
        data["test_targets"] = test_targets
    contents = json.dumps(data, indent=2)
    return _write_text_file(path, f"{contents}\n")


def _confirm_init_root(root_dir: Path) -> bool:
    prompt = f"Initialize in current directory ({root_dir})? [y/N]: "
    try:
        response = input(prompt).strip().lower()
    except EOFError:
        return False
    return response in {"y", "yes"}


def _infer_project_name(base_dir: Path) -> str:
    name = base_dir.name or DEFAULT_PROJECT_NAME
    return name


def init_project(
    config: ResolvedBuildConfig,
    config_write_path: Optional[Path],
    base_dir: Path,
    project_name: Optional[str],
) -> int:
    """Create starter config and CMake files if they do not exist."""
    project = config["project"]
    if _validate_renderable_values(project):
        return 1
    sanitized_project_name = (
        _sanitize_project_name(project_name) if project_name else None
    )
    if sanitized_project_name:
        project["name"] = sanitized_project_name
    created_any = False

    if config_write_path and not config_write_path.exists():
        project_override: ProjectConfigOverrides = {}
        if sanitized_project_name:
            project_override["name"] = sanitized_project_name
        result = _write_default_build_config(
            config_write_path, _config_for_write(project_override)
        )
        if result != 0:
            return result
        info(f"created {config_write_path}")
        created_any = True

    cmake_path = base_dir / "CMakeLists.txt"
    if not cmake_path.exists():
        result = _write_text_file(
            cmake_path,
            _render_cmakelists(
                project,
                config["dependency_file_cmake"],
                config["dependency_file_cmake_abs"],
                config["dependency_local_function"],
                config["dependency_fetch_function"],
                config["dependency_cpm_function"],
            ),
        )
        if result != 0:
            return result
        info(f"created {cmake_path}")
        created_any = True

    main_sources = project.get("main_sources") or [DEFAULT_MAIN_SOURCE]
    main_path = base_dir / main_sources[0]
    if not main_path.exists():
        result = _write_text_file(main_path, _render_main_source(project, main_path))
        if result != 0:
            return result
        info(f"created {main_path}")
        created_any = True

    if not created_any:
        info("nothing to initialize; files already exist")
    return 0


def usage() -> None:
    print("usage: pycmkr <command> [args...]")
    print("")
    print("commands:")
    print("  clean (cl)       remove the build directory")
    print("  configure (c)    generate build files")
    print("  build (b)        configure (if needed) and build")
    print("  run (r)          build (if needed) and run the main binary")
    print("  test (t)         build (if needed) and run configured tests")
    print("  all (a)          configure, build, and run")
    print("  init (i) [path]  create a starter CMakeLists.txt and config if missing")
    print("  adddep (d, ad)  add a dependency (local on Linux or FetchContent)")
    print("  addcpmdep (cpm)  add a CPM dependency (header-only/static auto-detection)")
    print("                   upgrades the generated CPM bootstrap in CMakeLists.txt")
    print("  help (h)         show this help text")
    print("")
    print("options:")
    print("  --cc <path>      use a specific C compiler for configuration")
    print("  --config <path>  load build defaults from a JSON file (any command)")
    print("  --tag <tag>      specify git tag or branch for adddep/addcpmdep")
    print("  --type <t>       specify library type for addcpmdep (header|static)")
    print("  --include <p>    specify include dirs for addcpmdep (semicolon-separated)")
    print("  --sources <p>    specify source patterns for addcpmdep (semicolon-separated)")
    print("  --compile-options <p>  compile options for addcpmdep (semicolon-separated)")
    print("  --definitions <p>      definitions for addcpmdep (semicolon-separated)")
    print("")
    print("examples:")
    print("  pycmkr build")
    print("  pycmkr build --cc gcc")
    print("  pycmkr run -- --config app_config.json")
    print("  pycmkr test")
    print("  pycmkr test --target unit_tests")
    print("  pycmkr init")
    print("  pycmkr init MyProject")
    print("  pycmkr init ~/new_proj")
    print("  pycmkr init ~/coding/clang/new_proj")
    print(f"  pycmkr build --config {DEFAULT_CONFIG_FILE_NAME}")
    print("  pycmkr adddep raylib")
    print("  pycmkr ad raylib https://github.com/raysan5/raylib.git")
    print("  pycmkr adddep raylib https://github.com/raysan5/raylib.git --tag 5.0")
    print("  pycmkr cpm nlohmann_json https://github.com/nlohmann/json.git --tag v3.11.2")
    print("  pycmkr cpm mylib https://github.com/user/mylib.git --type static --include include")


def _dependency_file_path() -> Path:
    manager = globals()["config_manager"]
    return manager.dependency_file_resolved or manager.dependency_file


def _append_line(path: Path, line: str) -> int:
    """Append one line to a file, creating it and preserving a trailing newline."""
    try:
        existing = path.read_bytes() if path.exists() else b""
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as handle:
            if existing and not existing.endswith(b"\n"):
                handle.write("\n")
            handle.write(line + "\n")
    except OSError as exc:
        error(f"failed to update {path}: {exc}")
        return 1
    return 0


def _ensure_dependency_file() -> int:
    path = _dependency_file_path()
    if path.exists():
        return 0
    manager = globals()["config_manager"]
    header = [
        "# This file is managed by pycmkr (adddep, cpm).",
        "# Add custom dependencies with the helpers below.",
        "#",
        "# Examples:",
        f'#   {manager.dependency_local_function}("raylib")',
        f'#   {manager.dependency_fetch_function}("raylib" "https://github.com/raysan5/raylib.git")',
        f'#   {manager.dependency_cpm_function}("nlohmann_json" "https://github.com/nlohmann/json.git" GIT_TAG "v3.11.2")',
        "",
    ]
    return _write_text_file(path, "\n".join(header) + "\n")


def _cmake_call_first_arg(line: str, function: str) -> Optional[str]:
    """Return the first quoted argument of ``function(...)``, or None.

    Literal prefix parsing; no regular expressions. Callers pass a line that is
    already stripped of leading whitespace and known not to be a comment.
    """
    head = function + "("
    if not line.startswith(head):
        return None
    rest = line[len(head):].lstrip()
    if not rest.startswith('"'):
        return None
    end = rest.find('"', 1)
    if end < 0:
        return None
    return rest[1:end]


def _dependency_exists(name: str) -> bool:
    path = _dependency_file_path()
    if not path.exists():
        return False
    try:
        contents = path.read_text(encoding="utf-8")
    except OSError:
        return False
    manager = globals()["config_manager"]
    functions = (
        manager.dependency_local_function,
        manager.dependency_fetch_function,
        manager.dependency_cpm_function,
    )
    candidates = {name, _cmake_escape(name)}
    for line in contents.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        for function in functions:
            first_arg = _cmake_call_first_arg(stripped, function)
            if first_arg in candidates:
                return True
    return False


def _paths_have_pattern(paths: Iterable[Path], patterns: Iterable[str]) -> bool:
    for candidate in paths:
        if not candidate.is_dir():
            continue
        for pattern in patterns:
            if list(candidate.glob(pattern)):
                return True
    return False


def _headers_found(paths: Iterable[Path], name: str) -> bool:
    header_patterns = [
        f"{name}.h",
        os.path.join(name, f"{name}.h"),
        os.path.join(name, "*.h"),
    ]
    return _paths_have_pattern(paths, header_patterns)


def _pkg_config_exists(name: str) -> bool:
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


def _parse_env_paths(var_names: Iterable[str]) -> list[Path]:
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


def _fallback_paths(
    env_vars: Iterable[str],
    default_paths: Iterable[str],
    glob_patterns: Iterable[str],
) -> list[Path]:
    env_paths = _parse_env_paths(env_vars)
    if env_paths:
        return env_paths
    paths = [Path(item) for item in default_paths]
    for pattern in glob_patterns:
        paths.extend(Path(match) for match in glob.glob(pattern))
    return paths


def _local_dependency_found(name: str) -> bool:
    if _pkg_config_exists(name):
        return True
    if is_windows():
        return _windows_dependency_found(name)
    if is_macos():
        return _macos_dependency_found(name)
    return _linux_dependency_found(name)


def _windows_dependency_found(name: str) -> bool:
    lib_paths = _parse_env_paths(["LIB"])
    include_paths = _parse_env_paths(["INCLUDE"])
    bin_paths = _parse_env_paths(["PATH"])
    lib_patterns = [
        f"{name}.lib",
        f"lib{name}.lib",
        f"{name}.dll",
        f"lib{name}.a",
    ]
    if _paths_have_pattern(lib_paths, lib_patterns):
        return True
    if _paths_have_pattern(bin_paths, [f"{name}.dll"]):
        return True
    return _headers_found(include_paths, name)


def _macos_dependency_found(name: str) -> bool:
    lib_paths = _fallback_paths(
        ["LIBRARY_PATH", "DYLD_LIBRARY_PATH"],
        [
            "/usr/local/lib",
            "/opt/homebrew/lib",
            "/usr/lib",
            "/opt/local/lib",
        ],
        ["/opt/homebrew/*/lib", "/opt/local/*/lib"],
    )
    include_paths = _fallback_paths(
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
    if _paths_have_pattern(lib_paths, lib_patterns):
        return True
    return _headers_found(include_paths, name)


def _linux_dependency_found(name: str) -> bool:
    lib_paths = _fallback_paths(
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
    include_paths = _fallback_paths(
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
    if _paths_have_pattern(lib_paths, lib_patterns):
        return True
    return _headers_found(include_paths, name)


def _cmake_escape(value: str) -> str:
    value = value.replace("\\", "\\\\").replace('"', '\\"')
    value = value.replace("$", "\\$")
    value = value.replace(";", "\\;")
    value = value.replace("#", "\\#")
    return value


def _github_owner_and_repo(path: str) -> Optional[tuple[str, str]]:
    """Parse ``/<owner>/<repo>[.git]`` into its owner and repository parts."""
    segments = [segment for segment in path.split("/") if segment]
    if len(segments) != 2:
        return None
    owner, repo = segments
    if repo.endswith(".git"):
        repo = repo[:-4]
    if not owner or not repo:
        return None
    return (owner, repo)


def _validate_https_git_url(url: str) -> tuple[bool, Optional[str]]:
    parsed = urlsplit(url)
    if parsed.scheme != "https" or not parsed.netloc:
        return (False, "URL must be a valid HTTPS URL")
    if parsed.query or parsed.fragment:
        return (False, "URL must not contain a query string or fragment")
    host = (parsed.hostname or "").lower()
    if host == "github.com" and _github_owner_and_repo(parsed.path) is None:
        return (
            False,
            "GitHub URL must be in format 'https://github.com/{owner}/{repo}.git'",
        )
    return (True, None)


def _validate_ssh_git_url(url: str) -> tuple[bool, Optional[str]]:
    rest = url[len("git@"):]
    separator = rest.find(":")
    if separator < 0:
        return (
            False,
            "SSH URL must be in format 'git@host:{owner}/{repo}.git'",
        )
    host = rest[:separator].lower()
    path = rest[separator + 1:]
    if host == "github.com" and _github_owner_and_repo(path) is None:
        return (
            False,
            "GitHub SSH URL must be in format 'git@github.com:{owner}/{repo}.git'",
        )
    return (True, None)


def _validate_git_url(url: str) -> tuple[bool, Optional[str]]:
    """Validate git URL for security and format.

    Returns (is_valid, error_message). If is_valid is True, error_message is None.
    """
    dangerous_chars = [";", "#", "?", "{", "}", "`", "&", "|", ">", "<", "\\"]
    for char in dangerous_chars:
        if char in url:
            return False, f"URL must not contain '{char}'"

    if "${" in url:
        return False, "URL must not contain variable expansion patterns"

    if "http://" in url:
        return False, "URL must use HTTPS, not HTTP"

    url_lower = url.lower()
    if url_lower.startswith("https://"):
        return _validate_https_git_url(url)
    if url_lower.startswith("git@"):
        return _validate_ssh_git_url(url)
    return False, "URL must start with 'https://' or 'git@'"


_ALLOWED_DEP_NAME_CHARS = set(
    "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_.-"
)


def _dep_name_problem(name: str) -> Optional[str]:
    for char in name:
        if char not in _ALLOWED_DEP_NAME_CHARS:
            return (
                "dependency name may only contain letters, digits, "
                f"'_', '.' and '-' (got {char!r})"
            )
    return None


def _ref_problem(value: str) -> Optional[str]:
    for char in ("\n", "\r", ";", "#", '"'):
        if char in value:
            return "tag/branch contains invalid characters"
    return None


def _git_url_problem(url: str) -> Optional[str]:
    is_valid, message = _validate_git_url(url)
    if is_valid:
        return None
    return message or "URL is not valid"


def _cpm_source_problem(source: str) -> Optional[str]:
    lowered = source.lower()
    if "://" in lowered or lowered.startswith("git@"):
        return _git_url_problem(source)
    if not (
        source.startswith("./")
        or source.startswith("../")
        or Path(source).expanduser().is_absolute()
    ):
        return (
            "dependency source must be a git URL or a path starting with "
            "'./', '../' or '/'"
        )
    if not Path(source).expanduser().exists():
        return f"dependency path does not exist: {source}"
    return None


def _cli_token_problem(values: Sequence[str]) -> Optional[str]:
    for value in values:
        if not value.strip():
            return "entries must not be empty"
        problem = _cmake_token_problem(value)
        if problem:
            return f"{value!r} {problem}"
    return None


def _add_dependency(
    name: str, git_url: Optional[str], git_tag: Optional[str] = None
) -> int:
    name = name.strip()
    if not name:
        error("usage: pycmkr adddep <name> [git_url] [--tag <tag_or_branch>]")
        return 2
    problem = _dep_name_problem(name)
    if problem:
        error(problem)
        return 2

    if git_url:
        if "\n" in git_url or "\r" in git_url:
            error("dependency URL must not include newlines")
            return 2
        problem = _git_url_problem(git_url)
        if problem:
            error(problem)
            return 2

    if git_tag:
        problem = _ref_problem(git_tag)
        if problem:
            error(problem)
            return 2

    if _dependency_exists(name):
        info(f"dependency '{name}' already exists in {_dependency_file_path()}")
        return 0

    if not git_url and not _local_dependency_found(name):
        error(
            f"dependency '{name}' not found locally. "
            "Provide a git URL or check the name (e.g., 'ryalib' vs 'raylib')."
        )
        return 2

    result = _ensure_dependency_file()
    if result != 0:
        return result

    path = _dependency_file_path()
    manager = globals()["config_manager"]
    escaped_name = _cmake_escape(name)
    if git_url:
        escaped_url = _cmake_escape(git_url)
        if git_tag:
            escaped_tag = _cmake_escape(git_tag)
            line = (
                f'{manager.dependency_fetch_function}('
                f'"{escaped_name}" "{escaped_url}" "{escaped_tag}")'
            )
        else:
            line = (
                f'{manager.dependency_fetch_function}'
                f'("{escaped_name}" "{escaped_url}")'
            )
    else:
        line = f'{manager.dependency_local_function}("{escaped_name}")'

    result = _append_line(path, line)
    if result != 0:
        return result

    info(f"added dependency '{name}' to {path}")
    return 0


def _migrate_cpm_bootstrap(cpm_fn: str) -> None:
    """Upgrade the legacy eager CPM block to the lazy bootstrap, once.

    Only the exact legacy block directly after the generated helper signature
    is rewritten. Anything else is reported and left alone so that adding the
    dependency is never blocked.
    """
    manager = globals()["config_manager"]
    root = manager.project_root
    if root is None:
        return
    path = root / "CMakeLists.txt"
    if not path.exists():
        return
    try:
        original = path.read_bytes()
    except OSError as exc:
        info(f"could not read {path}: {exc}")
        return
    try:
        contents = original.decode("utf-8")
    except UnicodeDecodeError:
        info(f"{path} is not UTF-8; leaving the CPM bootstrap alone")
        return
    if CPM_BOOTSTRAP_MARKER in contents:
        return
    newline = "\r\n" if "\r\n" in contents else "\n"
    legacy = LEGACY_CPM_BOOTSTRAP_TEXT
    bootstrap = CPM_BOOTSTRAP_TEXT
    if newline != "\n":
        legacy = legacy.replace("\n", newline)
        bootstrap = bootstrap.replace("\n", newline)
    signature = f"function({cpm_fn} name git_url){newline}"
    if legacy not in contents or signature not in contents:
        info(f"{path} has no known CPM bootstrap; leaving it unchanged")
        return
    migrated = contents.replace(legacy, "", 1)
    migrated = migrated.replace(signature, signature + bootstrap, 1)
    try:
        path.write_bytes(migrated.encode("utf-8"))
    except OSError as exc:
        info(f"could not update {path}: {exc}")
        return
    info(f"migrated CPM bootstrap in {path}")


def _add_cpm_dependency(
    name: str,
    git_url: str,
    git_tag: Optional[str] = None,
    lib_type: Optional[str] = None,
    include_dirs: Optional[list[str]] = None,
    sources: Optional[list[str]] = None,
    compile_options: Optional[list[str]] = None,
    definitions: Optional[list[str]] = None,
) -> int:
    name = name.strip()
    if not name:
        error("usage: pycmkr addcpmdep <name> <git_url> [options]")
        return 2
    problem = _dep_name_problem(name)
    if problem:
        error(problem)
        return 2

    if "\n" in git_url or "\r" in git_url:
        error("dependency URL must not include newlines")
        return 2
    problem = _cpm_source_problem(git_url)
    if problem:
        error(problem)
        return 2

    if git_tag:
        problem = _ref_problem(git_tag)
        if problem:
            error(problem)
            return 2

    if lib_type is not None and lib_type not in _ALLOWED_DEPENDENCY_TYPES:
        error("--type must be one of: " + ", ".join(_ALLOWED_DEPENDENCY_TYPES))
        return 2

    for option, values in (
        ("--include", include_dirs),
        ("--sources", sources),
        ("--compile-options", compile_options),
        ("--definitions", definitions),
    ):
        if values is None:
            continue
        problem = _cli_token_problem(values)
        if problem:
            error(f"{option}: {problem}")
            return 2

    _migrate_cpm_bootstrap(globals()["config_manager"].dependency_cpm_function)

    if _dependency_exists(name):
        info(f"dependency '{name}' already exists in {_dependency_file_path()}")
        return 0

    result = _ensure_dependency_file()
    if result != 0:
        return result

    path = _dependency_file_path()
    manager = globals()["config_manager"]
    args = [f'"{_cmake_escape(name)}"', f'"{_cmake_escape(git_url)}"']
    if git_tag:
        args.append(f'GIT_TAG "{_cmake_escape(git_tag)}"')
    if lib_type:
        args.append(f'TYPE "{_cmake_escape(lib_type)}"')
    for option, values in (
        ("INCLUDE_DIRS", include_dirs),
        ("SOURCES", sources),
        ("COMPILE_OPTIONS", compile_options),
        ("DEFINITIONS", definitions),
    ):
        if values:
            joined = ";".join(_cmake_escape(value) for value in values)
            args.append(f'{option} "{joined}"')
    line = f"{manager.dependency_cpm_function}({' '.join(args)})"

    result = _append_line(path, line)
    if result != 0:
        return result

    info(f"added cpm dependency '{name}' to {path}")
    return 0


def ensure_configured(compiler: Optional[str] = None) -> int:
    _clean_if_compiler_mismatch(compiler)
    if compiler or not build_dir().exists():
        return cmake_configure(compiler)
    return 0


def ensure_built(compiler: Optional[str] = None) -> int:
    result = ensure_configured(compiler)
    if result != 0:
        return result
    return cmake_build()


def _parse_global_options(
    args: Sequence[str],
) -> tuple[int, Optional[str], Optional[str], list[str]]:
    """Split --cc/--config out of the argument list for every command."""
    compiler: Optional[str] = None
    config_path: Optional[str] = None
    parsed_args: list[str] = []
    index = 0
    while index < len(args):
        arg = args[index]
        if arg == "--":
            parsed_args.extend(args[index:])
            break
        if arg == "--config":
            if index + 1 >= len(args) or args[index + 1] == "--":
                error("usage: --config <path>")
                return (2, None, None, [])
            config_path = args[index + 1]
            index += 2
            continue
        if arg.startswith("--config="):
            config_path = arg.split("=", 1)[1]
            if not config_path:
                error("usage: --config <path>")
                return (2, None, None, [])
            index += 1
            continue
        if arg == "--cc":
            if index + 1 >= len(args) or args[index + 1] == "--":
                error("usage: --cc <compiler>")
                return (2, None, None, [])
            compiler = args[index + 1]
            index += 2
            continue
        if arg.startswith("--cc="):
            compiler = arg.split("=", 1)[1]
            if not compiler:
                error("usage: --cc <compiler>")
                return (2, None, None, [])
            index += 1
            continue
        parsed_args.append(arg)
        index += 1
    return (0, compiler, config_path, parsed_args)


def _prepare_config(
    command: str,
    base_dir: Optional[Path],
    config_path: Optional[str],
) -> tuple[int, Optional[Path]]:
    """Discover, load and apply configuration for any command.

    Returns (status, config_write_path). adddep/addcpmdep work without a config
    file, but an explicitly requested config must exist.
    """
    manager = globals()["config_manager"]
    writes_config = command == "init"
    allow_missing = command in {"init", "adddep", "addcpmdep"}
    config_env = os.environ.get("BUILD_CONFIG_FILE")
    explicit_config = config_path is not None or bool(config_env)
    known_configs = [DEFAULT_CONFIG_FILE_NAME]
    config_write_path: Optional[Path] = None
    config_candidate: Optional[Path] = None

    if writes_config and base_dir is not None and not explicit_config:
        config_candidate = base_dir / known_configs[0]
        config_write_path = config_candidate
    elif config_path is not None:
        base = base_dir if writes_config and base_dir is not None else Path.cwd()
        config_candidate, _ = _expand_and_normalize(config_path, base)
    elif config_env:
        config_candidate, _ = _expand_and_normalize(config_env, Path.cwd())
    else:
        config_candidate = _discover_config_path(Path.cwd(), known_configs)

    if config_candidate is None:
        if writes_config and base_dir is not None:
            config_candidate = base_dir / known_configs[0]
            config_write_path = config_candidate
        elif not allow_missing:
            error("no build config found; pass --config or set BUILD_CONFIG_FILE")
            return (2, None)

    if config_candidate is not None:
        manager.set_config_path(config_candidate)
        if config_candidate.exists():
            result = _apply_config_file(config_candidate)
            if result != 0:
                return (result, None)
        elif writes_config:
            config_write_path = config_candidate
        elif explicit_config:
            error(f"config file {config_candidate} not found")
            return (2, None)

    _apply_env_overrides()
    project_root = _resolve_project_root(config_candidate)
    result = _resolve_config_paths(project_root)
    if result != 0:
        return (result, None)
    return (0, config_write_path)


def _run_adddep(args: Sequence[str]) -> int:
    if not args or len(args) > 4:
        error("usage: pycmkr adddep <name> [git_url] [--tag <tag_or_branch>]")
        return 2
    name = args[0]
    git_url: Optional[str] = None
    git_tag: Optional[str] = None

    index = 1
    while index < len(args):
        if args[index] == "--tag":
            if index + 1 >= len(args):
                error("usage: --tag requires a value")
                return 2
            git_tag = args[index + 1]
            index += 2
        else:
            if git_url is None:
                git_url = args[index]
                index += 1
            else:
                error("usage: pycmkr adddep <name> [git_url] [--tag <tag_or_branch>]")
                return 2

    return _add_dependency(name, git_url, git_tag)


def _run_addcpmdep(args: Sequence[str]) -> int:
    if not args:
        error("usage: pycmkr addcpmdep <name> <git_url> [options]")
        return 2
    name = args[0]
    git_url: Optional[str] = None
    git_tag: Optional[str] = None
    lib_type: Optional[str] = None
    include_dirs: Optional[list[str]] = None
    sources: Optional[list[str]] = None
    compile_options: Optional[list[str]] = None
    definitions: Optional[list[str]] = None

    index = 1
    while index < len(args):
        arg = args[index]
        if arg in {
            "--tag",
            "--type",
            "--include",
            "--sources",
            "--compile-options",
            "--definitions",
        }:
            if index + 1 >= len(args):
                error(f"usage: {arg} requires a value")
                return 2
            value = args[index + 1]
            if arg == "--tag":
                git_tag = value
            elif arg == "--type":
                lib_type = value
            elif arg == "--include":
                include_dirs = value.split(";")
            elif arg == "--sources":
                sources = value.split(";")
            elif arg == "--compile-options":
                compile_options = value.split(";")
            else:
                definitions = value.split(";")
            index += 2
        else:
            if git_url is None:
                git_url = arg
                index += 1
            else:
                error("usage: pycmkr addcpmdep <name> <git_url> [options]")
                return 2

    if not git_url:
        error("usage: pycmkr addcpmdep <name> <git_url> [options]")
        return 2

    return _add_cpm_dependency(
        name,
        git_url,
        git_tag,
        lib_type,
        include_dirs,
        sources,
        compile_options,
        definitions,
    )


def main() -> int:
    if len(sys.argv) < 2:
        usage()
        return 2

    command = sys.argv[1]
    if command in {"-v", "--version"}:
        try:
            version = importlib.metadata.version("pycmkr")
        except importlib.metadata.PackageNotFoundError:
            version = "0.1.0"
        print(f"pycmkr {version}")
        return 0
    args = sys.argv[2:]

    aliases = {
        "cl": "clean",
        "c": "configure",
        "b": "build",
        "r": "run",
        "t": "test",
        "a": "all",
        "i": "init",
        "d": "adddep",
        "ad": "adddep",
        "cpm": "addcpmdep",
        "h": "help",
    }
    command = aliases.get(command, command)
    if command in {"help", "-h", "--help"}:
        usage()
        return 0
    status, compiler, config_path, args = _parse_global_options(args)
    if status != 0:
        return status
    if args and args[0] == "--":
        args = args[1:]

    base_dir = None
    project_name: Optional[str] = None
    if command == "init":
        if len(args) > 1:
            error("usage: pycmkr init [path]")
            return 2
        if args:
            path_arg = args[0].strip()
            if not path_arg:
                error("usage: pycmkr init [path]")
                return 2
            base_dir = Path(path_arg).expanduser()
            project_name = _infer_project_name(base_dir.resolve())
        else:
            base_dir = Path.cwd()
            if not _confirm_init_root(base_dir):
                info("init canceled")
                return 1
            project_name = _infer_project_name(base_dir)

    status, config_write_path = _prepare_config(command, base_dir, config_path)
    if status != 0:
        return status
    resolved_config = _resolve_config()

    if command == "adddep":
        return _run_adddep(args)
    if command == "addcpmdep":
        return _run_addcpmdep(args)

    if command == "init":
        if base_dir is None:
            error("missing base directory for init")
            return 2
        if project_name is None:
            error("missing project name for init")
            return 2
        if not base_dir.exists():
            try:
                base_dir.mkdir(parents=True, exist_ok=True)
            except OSError as exc:
                error(f"failed to create {base_dir}: {exc}")
                return 1
        return init_project(resolved_config, config_write_path, base_dir, project_name)

    if command == "configure":
        _clean_if_compiler_mismatch(compiler)
        return cmake_configure(compiler)
    if command == "clean":
        return clean_build_dir()
    if command == "build":
        return ensure_built(compiler)
    if command == "run":
        result = ensure_built(compiler)
        if result != 0:
            return result
        return run_executable(resolved_config, args)
    if command == "test":
        result = ensure_configured(compiler)
        if result != 0:
            return result
        target = resolved_config["default_test_target"]
        targets = resolved_config["test_targets"]
        if args:
            if len(args) == 2 and args[0] in {"--target", "-t"}:
                target = args[1]
                targets = [target]
            else:
                error("usage: pycmkr test [--target name]")
                return 2
        if not targets:
            if target:
                targets = [target]
            else:
                error("no test targets configured")
                return 2
        return run_tests(resolved_config, targets)
    if command == "all":
        result = cmake_configure(compiler)
        if result != 0:
            return result
        result = cmake_build()
        if result != 0:
            return result
        return run_executable(resolved_config, args)

    error(f"unknown command '{command}'")
    usage()
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
