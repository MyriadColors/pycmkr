"""Shared builders for the pycmkr test suite."""

from pathlib import Path

from pycmkr import cli as main


def make_manager(
    project_root: Path | None = None,
    dependency_file: Path | None = None,
) -> main.BuildConfigManager:
    manager = main.BuildConfigManager()
    if project_root is not None:
        manager.project_root = project_root
    if dependency_file is not None:
        manager.dependency_file_resolved = dependency_file
    return manager


def make_project() -> main.ProjectConfig:
    return main._default_project_config()
