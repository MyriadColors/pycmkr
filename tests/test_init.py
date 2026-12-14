"""Tests for ``pycmkr init``."""

import json
import sys
from pathlib import Path

from pycmkr import cli
from pycmkr.config import BuildConfigManager, resolve_config, resolve_config_paths
from pycmkr.init import init_project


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
