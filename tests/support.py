"""Shared builders for the pycmkr test suite."""

from pathlib import Path

from pycmkr.config import BuildConfigManager, default_project_config
from pycmkr.types import ProjectConfig, ResolvedBuildConfig


def make_manager(
    project_root: Path | None = None,
    dependency_file: Path | None = None,
) -> BuildConfigManager:
    manager = BuildConfigManager()
    if project_root is not None:
        manager.project_root = project_root
    if dependency_file is not None:
        manager.dependency_file_resolved = dependency_file
    return manager


def make_project() -> ProjectConfig:
    return default_project_config()


def make_resolved_config(
    build_dir: Path, main_target: str = "app"
) -> ResolvedBuildConfig:
    project = default_project_config()
    project["main_target"] = main_target
    return {
        "project_root": build_dir.parent,
        "build_dir": build_dir,
        "default_test_target": None,
        "test_targets": [],
        "dependency_file": build_dir.parent / "dependencies.cmake",
        "dependency_file_cmake": Path("dependencies.cmake"),
        "dependency_file_cmake_abs": False,
        "dependency_local_function": "project_add_local_dependency",
        "dependency_fetch_function": "project_add_fetch_dependency",
        "dependency_cpm_function": "project_add_cpm_dependency",
        "project": project,
    }
