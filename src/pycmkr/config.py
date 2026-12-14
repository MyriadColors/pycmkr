"""Build configuration state, loading and path resolution."""

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Mapping, Optional

from .console import error
from .constants import (
    DEFAULT_BUILD_DIR,
    DEFAULT_C_STANDARD,
    DEFAULT_DEPENDENCY_CPM_FUNCTION,
    DEFAULT_DEPENDENCY_FETCH_FUNCTION,
    DEFAULT_DEPENDENCY_FILE,
    DEFAULT_DEPENDENCY_LOCAL_FUNCTION,
    DEFAULT_MAIN_SOURCE,
    DEFAULT_MAIN_TARGET,
    DEFAULT_MIN_CMAKE,
    DEFAULT_PROJECT_LANGUAGES,
    DEFAULT_PROJECT_NAME,
)
from .paths import expand_and_normalize, path_is_within, realpath_with_missing
from .types import (
    BuildConfig,
    OptionalPathLike,
    PathLike,
    ProjectConfig,
    ProjectConfigOverrides,
    ResolvedBuildConfig,
    WriteConfig,
)
from .validation import validate_and_normalize_project
from .validators import validate_non_empty_string, validate_string_list


def empty_project_overrides() -> ProjectConfigOverrides:
    return {}


@dataclass(slots=True)
class BuildConfigManager:
    build_dir: Path = DEFAULT_BUILD_DIR
    default_test_target: Optional[str] = None
    test_targets: list[str] = field(default_factory=list)
    dependency_file: Path = DEFAULT_DEPENDENCY_FILE
    dependency_local_function: str = DEFAULT_DEPENDENCY_LOCAL_FUNCTION
    dependency_fetch_function: str = DEFAULT_DEPENDENCY_FETCH_FUNCTION
    dependency_cpm_function: str = DEFAULT_DEPENDENCY_CPM_FUNCTION
    project: ProjectConfigOverrides = field(
        default_factory=empty_project_overrides
    )
    project_root: Optional[Path] = None
    build_dir_resolved: Optional[Path] = None
    dependency_file_resolved: Optional[Path] = None
    dependency_file_cmake: Optional[Path] = None
    dependency_file_cmake_abs: bool = False
    config_path: Optional[Path] = None

    def to_dict(self) -> BuildConfig:
        data: BuildConfig = {
            "build_dir": self.build_dir,
            "default_test_target": self.default_test_target,
            "test_targets": self.test_targets,
            "dependency_file": self.dependency_file,
            "dependency_local_function": self.dependency_local_function,
            "dependency_fetch_function": self.dependency_fetch_function,
            "dependency_cpm_function": self.dependency_cpm_function,
            "project": self.project,
            "project_root": self.project_root,
            "build_dir_resolved": self.build_dir_resolved,
            "dependency_file_resolved": self.dependency_file_resolved,
            "dependency_file_cmake": self.dependency_file_cmake,
            "dependency_file_cmake_abs": self.dependency_file_cmake_abs,
            "config_path": self.config_path,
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
            project=config["project"] or {},
            project_root=config["project_root"],
            build_dir_resolved=config["build_dir_resolved"],
            dependency_file_resolved=config["dependency_file_resolved"],
            dependency_file_cmake=config["dependency_file_cmake"],
            dependency_file_cmake_abs=config["dependency_file_cmake_abs"],
            config_path=config["config_path"],
        )


def sanitize_project_name(name: str) -> str:
    cleaned = "".join(
        char if char.isascii() and (char.isalnum() or char == "_") else "_"
        for char in name.strip()
    )
    return cleaned or DEFAULT_PROJECT_NAME


def default_project_config() -> ProjectConfig:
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


def resolve_project_config(manager: BuildConfigManager) -> ProjectConfig:
    defaults = default_project_config()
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
        merged["name"] = sanitize_project_name(Path.cwd().name)
    else:
        merged["name"] = sanitize_project_name(merged["name"])
    if not project.get("main_sources"):
        merged["main_sources"] = defaults["main_sources"]
    if not project.get("languages"):
        merged["languages"] = defaults["languages"]
    return merged


def resolve_config(manager: BuildConfigManager) -> ResolvedBuildConfig:
    project = resolve_project_config(manager)
    if manager.project_root is None:
        raise RuntimeError("project root is not set; call resolve_config_paths first")
    if manager.dependency_file_cmake is None:
        raise RuntimeError(
            "dependency file path is not set; call resolve_config_paths first"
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


def apply_build_level_config(
    data: Mapping[str, object], manager: BuildConfigManager
) -> int:
    """Validate and apply top-level build configuration fields."""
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
    result, validated = validate_non_empty_string(build_dir, "build_dir")
    if result:
        return 1
    if validated is not None:
        manager.build_dir = Path(validated)

    test_target = data.get("default_test_target")
    result, validated = validate_non_empty_string(test_target, "default_test_target")
    if result:
        return 1
    if validated is not None:
        manager.default_test_target = validated

    test_targets = data.get("test_targets")
    result, validated_list = validate_string_list(test_targets, "test_targets")
    if result:
        return 1
    if validated_list is not None:
        manager.test_targets = validated_list

    dependency_file = data.get("dependency_file")
    result, validated = validate_non_empty_string(dependency_file, "dependency_file")
    if result:
        return 1
    if validated is not None:
        manager.dependency_file = Path(validated)

    local_fn = data.get("dependency_local_function")
    result, validated = validate_non_empty_string(
        local_fn, "dependency_local_function"
    )
    if result:
        return 1
    if validated is not None:
        manager.dependency_local_function = validated

    fetch_fn = data.get("dependency_fetch_function")
    result, validated = validate_non_empty_string(
        fetch_fn, "dependency_fetch_function"
    )
    if result:
        return 1
    if validated is not None:
        manager.dependency_fetch_function = validated

    cpm_fn = data.get("dependency_cpm_function")
    result, validated = validate_non_empty_string(
        cpm_fn, "dependency_cpm_function"
    )
    if result:
        return 1
    if validated is not None:
        manager.dependency_cpm_function = validated

    return 0


def apply_config_file(path: Path, manager: BuildConfigManager) -> int:
    """Load and validate a JSON config file into ``manager``."""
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
    result = apply_build_level_config(data_dict, manager)
    if result:
        return 1

    project = data_dict.get("project")
    if project is not None:
        if not isinstance(project, dict):
            error(f"config file {path} project must be an object")
            return 1
        result, normalized = validate_and_normalize_project(project)
        if result:
            return 1
        current = manager.project.copy()
        current.update(normalized)
        manager.project = current

    return 0


def apply_env_overrides(manager: BuildConfigManager) -> None:
    build_dir_override = os.environ.get("BUILD_DIR")
    if build_dir_override:
        manager.build_dir = Path(build_dir_override)
    main_target_override = os.environ.get("MAIN_TARGET")
    if main_target_override:
        current = manager.project.copy()
        current["main_target"] = main_target_override
        manager.project = current
    test_target_override = os.environ.get("TEST_TARGET")
    if test_target_override:
        manager.default_test_target = test_target_override
    test_targets_override = os.environ.get("TEST_TARGETS")
    if test_targets_override:
        manager.test_targets = [
            entry.strip()
            for entry in test_targets_override.split(",")
            if entry.strip()
        ]
    dependency_file_override = os.environ.get("DEPENDENCY_FILE")
    if dependency_file_override:
        manager.dependency_file = Path(dependency_file_override)
    local_fn_override = os.environ.get("DEPENDENCY_LOCAL_FUNCTION")
    if local_fn_override:
        manager.dependency_local_function = local_fn_override
    fetch_fn_override = os.environ.get("DEPENDENCY_FETCH_FUNCTION")
    if fetch_fn_override:
        manager.dependency_fetch_function = fetch_fn_override
    cpm_fn_override = os.environ.get("DEPENDENCY_CPM_FUNCTION")
    if cpm_fn_override:
        manager.dependency_cpm_function = cpm_fn_override


def discover_config_path(
    start_dir: Path, names: list[str]
) -> Optional[Path]:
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


def resolve_project_root(config_path: OptionalPathLike) -> Path:
    if not config_path:
        return realpath_with_missing(Path.cwd())
    config_path = Path(config_path)
    if not config_path.is_absolute():
        config_path = Path.cwd() / config_path
    return realpath_with_missing(config_path.parent)


def resolve_dependency_file(
    project_root: Path, dependency_file: PathLike
) -> Optional[tuple[Path, Path, bool]]:
    candidate, cmake_is_abs = expand_and_normalize(dependency_file, project_root)
    project_root_real = realpath_with_missing(project_root)
    candidate_real = realpath_with_missing(candidate)
    if not path_is_within(candidate_real, project_root_real):
        error(
            f"dependency_file must resolve within {project_root_real}; got {candidate}"
        )
        return None

    if cmake_is_abs:
        cmake_path = candidate_real
    else:
        cmake_path = candidate_real.relative_to(project_root_real)

    return candidate_real, cmake_path, cmake_is_abs


def resolve_config_paths(project_root: Path, manager: BuildConfigManager) -> int:
    """Populate resolved paths on ``manager``."""
    manager.project_root = project_root

    resolved_build_dir, _ = expand_and_normalize(manager.build_dir, project_root)
    manager.build_dir_resolved = resolved_build_dir

    resolved = resolve_dependency_file(project_root, manager.dependency_file)
    if not resolved:
        return 1
    dependency_file, cmake_path, cmake_is_abs = resolved
    manager.dependency_file_resolved = dependency_file
    manager.dependency_file_cmake = cmake_path
    manager.dependency_file_cmake_abs = cmake_is_abs
    return 0


def config_for_write(
    manager: BuildConfigManager,
    project_override: Optional[ProjectConfigOverrides] = None,
) -> WriteConfig:
    project = resolve_project_config(manager)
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
