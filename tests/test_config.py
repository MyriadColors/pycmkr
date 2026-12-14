"""Tests for configuration loading, defaults and path resolution."""

import json
from pathlib import Path

from pycmkr.config import (
    BuildConfigManager,
    apply_build_level_config,
    apply_config_file,
    apply_env_overrides,
    discover_config_path,
    resolve_dependency_file,
    resolve_project_config,
)
from pycmkr.paths import realpath_with_missing


def test_apply_config_file_sets_fields(tmp_path):
    config = {
        "build_dir": "out",
        "default_test_target": "unit",
        "test_targets": ["unit", "integration"],
        "dependency_file": "deps.cmake",
        "dependency_local_function": "local_dep",
        "dependency_fetch_function": "fetch_dep",
        "project": {
            "name": "Demo",
            "main_target": "demo",
            "languages": ["CXX"],
            "main_sources": ["main.cpp"],
        },
    }
    path = tmp_path / "build_config.json"
    path.write_text(json.dumps(config), encoding="utf-8")
    manager = BuildConfigManager()

    result = apply_config_file(path, manager)

    assert result == 0
    assert manager.build_dir == Path("out")
    assert manager.default_test_target == "unit"
    assert manager.test_targets == ["unit", "integration"]
    assert manager.dependency_file == Path("deps.cmake")
    assert manager.dependency_local_function == "local_dep"
    assert manager.dependency_fetch_function == "fetch_dep"
    assert manager.project.get("name") == "Demo"
    assert manager.project.get("main_target") == "demo"
    assert manager.project.get("languages") == ["CXX"]
    assert manager.project.get("main_sources") == ["main.cpp"]


def test_apply_config_file_rejects_invalid_test_targets(tmp_path):
    path = tmp_path / "build_config.json"
    path.write_text(json.dumps({"test_targets": "nope"}), encoding="utf-8")

    result = apply_config_file(path, BuildConfigManager())

    assert result == 1


def test_apply_config_file_rejects_top_level_main_target(tmp_path):
    path = tmp_path / "build_config.json"
    path.write_text(json.dumps({"main_target": "app"}), encoding="utf-8")

    result = apply_config_file(path, BuildConfigManager())

    assert result == 1


def test_apply_env_overrides(monkeypatch):
    monkeypatch.setenv("BUILD_DIR", "custom_build")
    monkeypatch.setenv("MAIN_TARGET", "app")
    monkeypatch.setenv("TEST_TARGET", "unit_tests")
    monkeypatch.setenv("TEST_TARGETS", "unit_tests, integration_tests")
    monkeypatch.setenv("DEPENDENCY_FILE", "deps.cmake")
    monkeypatch.setenv("DEPENDENCY_LOCAL_FUNCTION", "local_dep")
    monkeypatch.setenv("DEPENDENCY_FETCH_FUNCTION", "fetch_dep")
    manager = BuildConfigManager()

    apply_env_overrides(manager)

    assert manager.build_dir == Path("custom_build")
    assert manager.default_test_target == "unit_tests"
    assert manager.test_targets == ["unit_tests", "integration_tests"]
    assert manager.dependency_file == Path("deps.cmake")
    assert manager.dependency_local_function == "local_dep"
    assert manager.dependency_fetch_function == "fetch_dep"
    assert manager.project.get("main_target") == "app"


def test_discover_config_path(tmp_path):
    root = tmp_path / "root"
    child = root / "child"
    grandchild = child / "grandchild"
    grandchild.mkdir(parents=True)
    config_path = root / "build_config.json"
    config_path.write_text("{}", encoding="utf-8")

    result = discover_config_path(grandchild, ["build_config.json"])

    assert result == config_path


def test_resolve_project_config_defaults_and_sanitizes_name(tmp_path, monkeypatch):
    project_root = tmp_path / "My Project!"
    project_root.mkdir()
    monkeypatch.chdir(project_root)
    manager = BuildConfigManager()
    manager.project = {"name": "", "languages": [], "main_sources": []}

    result = resolve_project_config(manager)

    assert result["name"] == "My_Project_"
    assert result["languages"] == ["C"]
    assert result["main_sources"] == ["main.c"]


def test_resolve_project_config_sanitizes_explicit_name():
    manager = BuildConfigManager()
    manager.project = {
        "name": "My Project!",
        "languages": ["C"],
        "main_sources": ["main.c"],
    }

    result = resolve_project_config(manager)

    assert result["name"] == "My_Project_"


def test_resolve_dependency_file_relative(tmp_path):
    project_root = tmp_path / "project"
    project_root.mkdir()

    resolved = resolve_dependency_file(project_root, Path("deps.cmake"))

    assert resolved is not None
    candidate, cmake_path, cmake_is_abs = resolved
    expected_root = realpath_with_missing(project_root)
    expected_candidate = realpath_with_missing(project_root / "deps.cmake")
    assert candidate == expected_candidate
    assert cmake_path == expected_candidate.relative_to(expected_root)
    assert cmake_is_abs is False


def test_resolve_dependency_file_absolute_inside_root(tmp_path):
    project_root = tmp_path / "project"
    project_root.mkdir()
    dependency = project_root / "deps.cmake"

    resolved = resolve_dependency_file(project_root, dependency)

    assert resolved is not None
    candidate, cmake_path, cmake_is_abs = resolved
    expected_candidate = realpath_with_missing(dependency)
    assert candidate == expected_candidate
    assert cmake_path == expected_candidate
    assert cmake_is_abs is True


def test_resolve_dependency_file_rejects_outside(tmp_path):
    project_root = tmp_path / "project"
    project_root.mkdir()

    resolved = resolve_dependency_file(project_root, Path("../deps.cmake"))

    assert resolved is None


def test_apply_build_level_config_valid_all_fields():
    data = {
        "build_dir": "out",
        "default_test_target": "unit",
        "test_targets": ["unit", "integration"],
        "dependency_file": "deps.cmake",
        "dependency_local_function": "local_dep",
        "dependency_fetch_function": "fetch_dep",
    }
    manager = BuildConfigManager()
    result = apply_build_level_config(data, manager)
    assert result == 0
    assert manager.build_dir == Path("out")
    assert manager.default_test_target == "unit"
    assert manager.test_targets == ["unit", "integration"]
    assert manager.dependency_file == Path("deps.cmake")
    assert manager.dependency_local_function == "local_dep"
    assert manager.dependency_fetch_function == "fetch_dep"


def test_apply_build_level_config_partial_fields():
    data = {"build_dir": "build"}
    manager = BuildConfigManager()
    result = apply_build_level_config(data, manager)
    assert result == 0
    assert manager.build_dir == Path("build")


def test_apply_build_level_config_invalid_build_dir():
    data = {"build_dir": ""}
    result = apply_build_level_config(data, BuildConfigManager())
    assert result == 1


def test_apply_build_level_config_invalid_test_targets_list():
    data = {"test_targets": "not a list"}
    result = apply_build_level_config(data, BuildConfigManager())
    assert result == 1


def test_apply_build_level_config_deprecated_main_target():
    data = {"main_target": "app"}
    result = apply_build_level_config(data, BuildConfigManager())
    assert result == 1


def test_apply_config_file_accepts_empty_project(tmp_path):
    path = tmp_path / "build_config.json"
    path.write_text(json.dumps({"project": {}}), encoding="utf-8")

    assert apply_config_file(path, BuildConfigManager()) == 0


def test_apply_config_file_rejects_non_string_test_targets(tmp_path):
    path = tmp_path / "build_config.json"
    path.write_text(json.dumps({"test_targets": ["a", 1]}), encoding="utf-8")

    assert apply_config_file(path, BuildConfigManager()) == 1


def test_apply_config_file_rejects_quote_in_include_dirs(tmp_path):
    path = tmp_path / "build_config.json"
    path.write_text(
        json.dumps({"project": {"include_dirs": ['inc" break']}}), encoding="utf-8"
    )

    assert apply_config_file(path, BuildConfigManager()) == 1


def test_apply_config_file_rejects_semicolon_in_main_target(tmp_path):
    path = tmp_path / "build_config.json"
    path.write_text(
        json.dumps({"project": {"main_target": "app;message(FATAL_ERROR x)"}}),
        encoding="utf-8",
    )

    assert apply_config_file(path, BuildConfigManager()) == 1


def test_apply_config_file_rejects_newline_in_extra_cmake_lines(tmp_path):
    path = tmp_path / "build_config.json"
    path.write_text(
        json.dumps({"project": {"extra_cmake_lines": ["one\ntwo"]}}),
        encoding="utf-8",
    )

    assert apply_config_file(path, BuildConfigManager()) == 1
