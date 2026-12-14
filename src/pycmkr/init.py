"""Project scaffolding: ``pycmkr init``."""

import json
from pathlib import Path
from typing import Optional

from .config import BuildConfigManager, config_for_write, sanitize_project_name
from .constants import DEFAULT_MAIN_SOURCE, DEFAULT_PROJECT_NAME
from .console import info
from .deps import (
    dependency_call_line,
    dependency_file_path,
    ensure_dependency_file,
)
from .files import append_line, write_text_file
from .paths import realpath_with_missing
from .render import render_cmakelists, render_main_source
from .types import (
    ProjectConfig,
    ProjectConfigOverrides,
    ResolvedBuildConfig,
    WriteConfig,
)
from .validation import validate_renderable_values


def write_default_build_config(path: Path, config: WriteConfig) -> int:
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
    return write_text_file(path, f"{contents}\n")


def confirm_init_root(root_dir: Path) -> bool:
    prompt = f"Initialize in current directory ({root_dir})? [y/N]: "
    try:
        response = input(prompt).strip().lower()
    except EOFError:
        return False
    return response in {"y", "yes"}


def infer_project_name(base_dir: Path) -> str:
    name = base_dir.name or DEFAULT_PROJECT_NAME
    return name


def _write_config_dependencies(
    manager: BuildConfigManager, project: ProjectConfig
) -> int:
    """Translate init-time config dependencies into the manifest, once."""
    manifest_path = dependency_file_path(manager)
    if manifest_path.exists():
        return 0
    if ensure_dependency_file(manager) != 0:
        return 1
    for dep_name, dep_config in project["dependencies"].items():
        git_url = dep_config.get("git_url")
        if not git_url:
            continue
        line = dependency_call_line(
            dep_name, git_url, dep_config, manager.dependency_cpm_function
        )
        if append_line(manifest_path, line) != 0:
            return 1
    info(f"created {manifest_path}")
    return 0


def init_project(
    manager: BuildConfigManager,
    config: ResolvedBuildConfig,
    config_write_path: Optional[Path],
    base_dir: Path,
    project_name: Optional[str],
) -> int:
    """Create starter config and CMake files if they do not exist."""
    project = config["project"]
    if validate_renderable_values(project):
        return 1
    sanitized_project_name = (
        sanitize_project_name(project_name) if project_name else None
    )
    if sanitized_project_name:
        project["name"] = sanitized_project_name
    if realpath_with_missing(base_dir) != config["project_root"]:
        info(
            f"note: config root is {config['project_root']}; build commands run there"
        )
    created_any = False

    if config_write_path and not config_write_path.exists():
        project_override: ProjectConfigOverrides = {}
        if sanitized_project_name:
            project_override["name"] = sanitized_project_name
        result = write_default_build_config(
            config_write_path, config_for_write(manager, project_override)
        )
        if result != 0:
            return result
        info(f"created {config_write_path}")
        created_any = True

    cmake_path = base_dir / "CMakeLists.txt"
    if not cmake_path.exists():
        manifest_path = dependency_file_path(manager)
        manifest_missing = not manifest_path.exists()
        result = _write_config_dependencies(manager, project)
        if result != 0:
            return result
        if manifest_missing:
            created_any = True
        result = write_text_file(
            cmake_path,
            render_cmakelists(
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
        result = write_text_file(main_path, render_main_source(project, main_path))
        if result != 0:
            return result
        info(f"created {main_path}")
        created_any = True

    if not created_any:
        info("nothing to initialize; files already exist")
    return 0
