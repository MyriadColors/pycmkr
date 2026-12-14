import json
import os
from pathlib import Path
import pytest
from pycmkr import cli as main
from pycmkr.cli import (
    BuildConfigManager,
    ProjectConfig,
    _validate_dependencies,
    _render_cmakelists,
    _add_cpm_dependency,
    _default_project_config,
    DEFAULT_DEPENDENCY_FILE,
)

def test_validate_dependencies_basic():
    deps = {
        "mylib": {
            "git_url": "https://github.com/user/mylib.git",
            "git_tag": "v1.0",
            "type": "static"
        }
    }
    res, validated = _validate_dependencies(deps)
    assert res == 0
    assert validated == deps

def test_validate_dependencies_complex():
    deps = {
        "mylib": {
            "git_url": "https://github.com/user/mylib.git",
            "include_dirs": ["include", "src"],
            "compile_options": ["-Wall"],
            "binary_urls": {"linux": "url1"}
        }
    }
    res, validated = _validate_dependencies(deps)
    assert res == 0
    assert validated is not None
    assert validated["mylib"].get("include_dirs") == ["include", "src"]
    assert validated["mylib"].get("binary_urls") == {"linux": "url1"}

def test_validate_dependencies_invalid():
    deps = {
        "mylib": {
            "include_dirs": "not a list"
        }
    }
    res, validated = _validate_dependencies(deps)
    assert res == 1
    assert validated is None

def test_render_cmakelists_cpm(tmp_path):
    project: ProjectConfig = {
        "name": "TestProj",
        "languages": ["C"],
        "min_cmake": "3.20",
        "c_standard": "11",
        "cxx_standard": None,
        "main_target": "main",
        "main_sources": ["main.c"],
        "test_targets": [],
        "include_dirs": [],
        "definitions": [],
        "compile_options": [],
        "link_libraries": [],
        "extra_cmake_lines": [],
        "dependencies": {
            "fmt": {
                "git_url": "https://github.com/fmtlib/fmt.git",
                "git_tag": "10.0.0"
            }
        }
    }
    output = _render_cmakelists(
        project,
        Path("deps.cmake"),
        False,
        "local_fn",
        "fetch_fn",
        "cpm_fn"
    )
    assert 'include("${CPM_SOURCE_LOCATION}")' in output
    assert 'function(cpm_fn name git_url)' in output
    assert 'cpm_fn("fmt" "https://github.com/fmtlib/fmt.git" GIT_TAG "10.0.0")' in output

def test_add_cpm_dependency_file_update(tmp_path, monkeypatch):
    dep_file = tmp_path / "dependencies.cmake"
    
    # Mock config_manager
    class MockManager:
        dependency_file_resolved = dep_file
        dependency_file = dep_file
        dependency_local_function = "project_add_local_dependency"
        dependency_fetch_function = "project_add_fetch_dependency"
        dependency_cpm_function = "project_add_cpm_dependency"
        project_root = tmp_path
    
    monkeypatch.setattr("pycmkr.cli.config_manager", MockManager())
    monkeypatch.setattr("pycmkr.cli._dependency_file_path", lambda: dep_file)
    
    res = _add_cpm_dependency("mylib", "https://github.com/user/mylib.git", git_tag="v1.0")
    assert res == 0
    
    contents = dep_file.read_text()
    assert 'project_add_cpm_dependency("mylib" "https://github.com/user/mylib.git" GIT_TAG "v1.0")' in contents


LEGACY_CMAKELISTS = "\n".join(
    [
        "cmake_minimum_required(VERSION 3.20)",
        "project(Demo LANGUAGES C)",
        "",
        'set(CPM_SOURCE_LOCATION "${CMAKE_CURRENT_LIST_DIR}/cmake/CPM.cmake")',
        'if(NOT EXISTS "${CPM_SOURCE_LOCATION}")',
        '  set(CPM_SOURCE_LOCATION "$ENV{HOME}/.cache/CPM/CPM.cmake")',
        "endif()",
        'if(NOT EXISTS "${CPM_SOURCE_LOCATION}")',
        "  file(DOWNLOAD https://github.com/cpm-cmake/CPM.cmake/releases/latest/download/CPM.cmake",
        '       "${CPM_SOURCE_LOCATION}")',
        "endif()",
        'include("${CPM_SOURCE_LOCATION}")',
        "",
        "add_executable(main main.c)",
        "",
        "function(project_add_cpm_dependency name git_url)",
        "  cmake_parse_arguments(",
        "    ARG",
        '    ""',
        '    "GIT_TAG;TYPE"',
        '    "INCLUDE_DIRS;SOURCES;COMPILE_OPTIONS;DEFINITIONS"',
        "    ${ARGN}",
        "  )",
        "endfunction()",
        "",
        'include("${CMAKE_SOURCE_DIR}/dependencies.cmake" OPTIONAL)',
        "",
    ]
)


def _render_default(cpm_fn: str = "project_add_cpm_dependency") -> str:
    return _render_cmakelists(
        _default_project_config(),
        Path("dependencies.cmake"),
        False,
        "project_add_local_dependency",
        "project_add_fetch_dependency",
        cpm_fn,
    )


def test_render_cmakelists_defers_cpm_bootstrap_to_the_helper():
    rendered = _render_default()
    helper = rendered.index("function(project_add_cpm_dependency name git_url)")

    assert rendered.index("file(DOWNLOAD") > helper
    assert rendered.index('include("${CPM_SOURCE_LOCATION}")') > helper
    assert main.CPM_BOOTSTRAP_MARKER in rendered[helper:]
    assert "releases/latest/download" not in rendered


def test_render_cmakelists_pins_and_verifies_cpm():
    rendered = _render_default()

    assert main.CPM_URL in rendered
    assert 'file(SHA256 "${_cpm_download}" _cpm_download_hash)' in rendered
    assert main.CPM_SHA256 in rendered
    assert "TLS_VERIFY ON" in rendered
    assert "file(MAKE_DIRECTORY" in rendered
    assert "file(RENAME" in rendered
    assert 'message(FATAL_ERROR "Failed to fetch CPM.cmake' in rendered
    assert "if(NOT CPM_URL)" in rendered
    assert "if(NOT CPM_SHA256)" in rendered
    assert "    DOWNLOAD_ONLY YES" in rendered
    for branch in (
        "ENV{XDG_CACHE_HOME}",
        "ENV{HOME}",
        "ENV{USERPROFILE}",
        "${CMAKE_BINARY_DIR}/_cpm_cache",
    ):
        assert branch in rendered


def test_render_cmakelists_cpm_heuristics_use_literal_segments():
    rendered = _render_default()

    assert "REGEX" not in rendered
    assert 'string(FIND "${file}" "${segment}" segment_index)' in rendered
    assert "_cpm_filter_noise_paths" in rendered
    for segment in (
        '"/examples/"',
        '"/tests/"',
        '"/test/"',
        '"/benchmarks/"',
        '"/docs/"',
        '"/samples/"',
    ):
        assert segment in rendered


def test_cpm_add_migrates_legacy_bootstrap_once(tmp_path):
    project_dir = tmp_path / "project"
    project_dir.mkdir()
    cmake_path = project_dir / "CMakeLists.txt"
    cmake_path.write_text(LEGACY_CMAKELISTS, encoding="utf-8")
    main.config_manager.set_project_root(project_dir)
    main.config_manager.set_dependency_file_resolved(project_dir / "dependencies.cmake")

    assert (
        _add_cpm_dependency("json", "https://github.com/nlohmann/json.git") == 0
    )

    migrated = cmake_path.read_text(encoding="utf-8")
    assert "releases/latest/download" not in migrated
    helper = migrated.index("function(project_add_cpm_dependency name git_url)\n")
    marker = migrated.index(main.CPM_BOOTSTRAP_MARKER)
    assert marker > helper
    assert migrated[helper:marker].count("\n") == 1
    assert 'include("${CMAKE_SOURCE_DIR}/dependencies.cmake" OPTIONAL)' in migrated
    dependency_file = project_dir / "dependencies.cmake"
    assert (
        'project_add_cpm_dependency("json" "https://github.com/nlohmann/json.git")'
        in dependency_file.read_text(encoding="utf-8")
    )

    snapshot = cmake_path.read_bytes()
    assert _add_cpm_dependency("fmt", "https://github.com/fmtlib/fmt.git") == 0
    assert cmake_path.read_bytes() == snapshot


def test_cpm_add_leaves_custom_cmake_untouched(tmp_path, capsys):
    project_dir = tmp_path / "project"
    project_dir.mkdir()
    cmake_path = project_dir / "CMakeLists.txt"
    custom = (
        "cmake_minimum_required(VERSION 3.20)\n"
        "project(Demo LANGUAGES C)\n"
        "# hand-rolled CPM setup\n"
        'include("${CMAKE_CURRENT_LIST_DIR}/cmake/CPM.cmake")\n'
    )
    cmake_path.write_text(custom, encoding="utf-8")
    main.config_manager.set_project_root(project_dir)
    main.config_manager.set_dependency_file_resolved(project_dir / "dependencies.cmake")

    assert _add_cpm_dependency("json", "https://github.com/nlohmann/json.git") == 0
    assert cmake_path.read_text(encoding="utf-8") == custom
    assert "no known CPM bootstrap" in capsys.readouterr().out


def test_cpm_duplicate_add_still_migrates_legacy_bootstrap(tmp_path):
    project_dir = tmp_path / "project"
    project_dir.mkdir()
    cmake_path = project_dir / "CMakeLists.txt"
    cmake_path.write_text(LEGACY_CMAKELISTS, encoding="utf-8")
    dependency_file = project_dir / "dependencies.cmake"
    dependency_file.write_text(
        'project_add_cpm_dependency("json" "https://github.com/nlohmann/json.git")\n',
        encoding="utf-8",
    )
    main.config_manager.set_project_root(project_dir)
    main.config_manager.set_dependency_file_resolved(dependency_file)

    assert _add_cpm_dependency("json", "https://github.com/nlohmann/json.git") == 0

    migrated = cmake_path.read_text(encoding="utf-8")
    assert main.CPM_BOOTSTRAP_MARKER in migrated
    assert "releases/latest/download" not in migrated
