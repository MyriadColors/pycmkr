"""Tests for ``pycmkr init``."""

import json
import sys
from pathlib import Path

from pycmkr import cli
from pycmkr.config import BuildConfigManager, resolve_config, resolve_config_paths
from pycmkr.init import init_project
from pycmkr.types import DependencyConfig, ResolvedBuildConfig


def test_init_project_sanitizes_project_name(tmp_path):
    project_root = tmp_path / "root"
    project_root.mkdir()
    manager = BuildConfigManager()
    assert resolve_config_paths(project_root, manager) == 0
    config = resolve_config(manager)

    config_path = project_root / "build_config.json"
    result = init_project(manager, config, config_path, project_root, "My Project!")

    assert result == 0
    assert json.loads(config_path.read_text(encoding="utf-8"))["project"]["name"] == (
        "My_Project_"
    )
    assert "project(My_Project_" in (project_root / "CMakeLists.txt").read_text(
        encoding="utf-8"
    )


def test_init_warns_when_base_dir_is_not_config_root(tmp_path, capsys):
    project_root = tmp_path / "root"
    project_root.mkdir()
    base_dir = project_root / "sub"
    base_dir.mkdir()
    manager = BuildConfigManager()
    assert resolve_config_paths(project_root, manager) == 0
    config = resolve_config(manager)

    config_path = project_root / "build_config.json"
    result = init_project(manager, config, config_path, base_dir, "Sub")

    assert result == 0
    assert (project_root / "build_config.json").exists()
    assert (base_dir / "CMakeLists.txt").exists()
    assert "note: config root is" in capsys.readouterr().out


def test_init_is_idempotent(tmp_path):
    project_root = tmp_path / "root"
    project_root.mkdir()
    manager = BuildConfigManager()
    assert resolve_config_paths(project_root, manager) == 0
    config = resolve_config(manager)

    config_path = project_root / "build_config.json"
    assert init_project(manager, config, config_path, project_root, "Root") == 0
    first = (project_root / "CMakeLists.txt").read_text(encoding="utf-8")

    assert init_project(manager, config, config_path, project_root, "Root") == 0
    second = (project_root / "CMakeLists.txt").read_text(encoding="utf-8")

    assert first == second


def test_init_rejects_cmake_token_from_env(tmp_path, monkeypatch):
    target = tmp_path / "project"
    monkeypatch.setenv("MAIN_TARGET", "app;message(FATAL_ERROR x)")
    monkeypatch.setattr(sys, "argv", ["pycmkr", "init", str(target)])

    assert cli.main() == 1
    assert not (target / "CMakeLists.txt").exists()


def _config_with_dependencies(
    project_root: Path, dependencies: dict[str, DependencyConfig]
) -> tuple[BuildConfigManager, ResolvedBuildConfig]:
    manager = BuildConfigManager()
    manager.project = {"dependencies": dependencies}
    assert resolve_config_paths(project_root, manager) == 0
    return manager, resolve_config(manager)


def test_init_writes_config_dependencies_to_manifest(tmp_path):
    project_root = tmp_path / "root"
    project_root.mkdir()
    manager, config = _config_with_dependencies(
        project_root,
        {
            "fmt": {
                "git_url": "https://github.com/fmtlib/fmt.git",
                "git_tag": "10.0.0",
            },
            "json": {
                "git_url": "https://github.com/nlohmann/json.git",
                "type": "header",
            },
        },
    )
    config_path = project_root / "build_config.json"

    assert init_project(manager, config, config_path, project_root, "Demo") == 0

    manifest = (project_root / "dependencies.cmake").read_text(encoding="utf-8")
    calls = [
        line
        for line in manifest.splitlines()
        if line.startswith('project_add_cpm_dependency("')
    ]
    assert len(calls) == 2
    assert (
        'project_add_cpm_dependency("fmt" "https://github.com/fmtlib/fmt.git" '
        'GIT_TAG "10.0.0")' in calls
    )
    cmake = (project_root / "CMakeLists.txt").read_text(encoding="utf-8")
    assert 'project_add_cpm_dependency("' not in cmake


def test_init_creates_header_only_manifest_without_dependencies(tmp_path):
    project_root = tmp_path / "root"
    project_root.mkdir()
    manager, config = _config_with_dependencies(project_root, {})

    config_path = project_root / "build_config.json"
    assert init_project(manager, config, config_path, project_root, "Demo") == 0

    manifest = project_root / "dependencies.cmake"
    assert manifest.exists()
    assert "managed by pycmkr" in manifest.read_text(encoding="utf-8")


def test_init_does_not_duplicate_manifest_entries(tmp_path):
    project_root = tmp_path / "root"
    project_root.mkdir()
    manager, config = _config_with_dependencies(
        project_root,
        {"fmt": {"git_url": "https://github.com/fmtlib/fmt.git"}},
    )
    config_path = project_root / "build_config.json"

    assert init_project(manager, config, config_path, project_root, "Demo") == 0
    first = (project_root / "dependencies.cmake").read_text(encoding="utf-8")

    assert init_project(manager, config, config_path, project_root, "Demo") == 0
    second = (project_root / "dependencies.cmake").read_text(encoding="utf-8")

    assert first == second


def test_init_skips_manifest_when_cmakelists_exists(tmp_path):
    project_root = tmp_path / "root"
    project_root.mkdir()
    (project_root / "CMakeLists.txt").write_text("custom\n", encoding="utf-8")
    manager, config = _config_with_dependencies(
        project_root,
        {"fmt": {"git_url": "https://github.com/fmtlib/fmt.git"}},
    )
    config_path = project_root / "build_config.json"

    assert init_project(manager, config, config_path, project_root, "Demo") == 0
    assert not (project_root / "dependencies.cmake").exists()


def test_init_leaves_an_existing_manifest_untouched(tmp_path):
    project_root = tmp_path / "root"
    project_root.mkdir()
    manifest = project_root / "dependencies.cmake"
    manifest.write_text("custom manifest\n", encoding="utf-8")
    manager, config = _config_with_dependencies(
        project_root,
        {"fmt": {"git_url": "https://github.com/fmtlib/fmt.git"}},
    )
    config_path = project_root / "build_config.json"

    assert init_project(manager, config, config_path, project_root, "Demo") == 0
    assert manifest.read_text(encoding="utf-8") == "custom manifest\n"
    assert (project_root / "CMakeLists.txt").exists()
