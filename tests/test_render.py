"""Tests for generated CMake and main-source rendering."""

from pathlib import Path

from pycmkr import constants
from pycmkr.config import default_project_config
from pycmkr.render import render_cmakelists, render_main_source
from pycmkr.types import ProjectConfig


def test_render_cmakelists_includes_dependency_and_project_options():
    project: ProjectConfig = {
        "name": "Demo",
        "languages": ["C", "CXX"],
        "min_cmake": "3.10",
        "c_standard": "23",
        "cxx_standard": "20",
        "main_target": "app",
        "main_sources": ["main.c"],
        "test_targets": [{"name": "unit_tests", "sources": ["unit_tests.c"]}],
        "include_dirs": ["include"],
        "definitions": ["USE_DEMO"],
        "compile_options": ["-Wall"],
        "link_libraries": ["m"],
        "extra_cmake_lines": ["# extra"],
        "dependencies": {},
    }

    rendered = render_cmakelists(
        project,
        Path("deps.cmake"),
        False,
        "local_dep",
        "fetch_dep",
        "cpm_dep",
    )

    assert "add_executable(app" in rendered
    assert "add_executable(unit_tests" in rendered
    assert 'include("${CMAKE_SOURCE_DIR}/deps.cmake" OPTIONAL)' in rendered
    assert "set(PROJECT_INCLUDE_DIRS" in rendered
    assert "set(PROJECT_DEFINITIONS" in rendered
    assert "set(PROJECT_COMPILE_OPTIONS" in rendered
    assert "set(PROJECT_LINK_LIBRARIES" in rendered
    assert "# extra" in rendered


def test_render_main_source_cpp():
    project = default_project_config()
    project["name"] = "Demo"
    result = render_main_source(project, Path("main.cpp"))

    assert "#include <iostream>" in result
    assert "Hello from Demo." in result


def test_render_cmakelists_fetch_function_with_tag():
    project: ProjectConfig = {
        "name": "Demo",
        "languages": ["C"],
        "min_cmake": "3.20",
        "main_target": "app",
        "main_sources": ["main.c"],
        "test_targets": [],
        "include_dirs": [],
        "definitions": [],
        "compile_options": [],
        "link_libraries": [],
        "extra_cmake_lines": [],
        "c_standard": None,
        "cxx_standard": None,
        "dependencies": {},
    }

    rendered = render_cmakelists(
        project, Path("deps.cmake"), False, "local_dep", "fetch_dep", "cpm_dep"
    )

    assert "function(fetch_dep name git_url [git_tag])" in rendered
    assert 'if(DEFINED git_tag AND NOT "${git_tag}" STREQUAL "")' in rendered
    assert "GIT_TAG ${git_tag}" in rendered
    assert "GIT_TAG HEAD" in rendered


def test_render_cmakelists_escapes_dependency_values():
    project = default_project_config()
    project["dependencies"] = {
        "fmt": {"git_url": "https://github.com/fmtlib/fmt.git", "git_tag": 'v1"0'}
    }

    rendered = render_cmakelists(
        project, Path("deps.cmake"), False, "local_dep", "fetch_dep", "cpm_dep"
    )

    assert 'GIT_TAG "v1\\"0"' in rendered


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
                "git_tag": "10.0.0",
            }
        },
    }
    output = render_cmakelists(
        project,
        Path("deps.cmake"),
        False,
        "local_fn",
        "fetch_fn",
        "cpm_fn",
    )
    assert 'include("${CPM_SOURCE_LOCATION}")' in output
    assert "function(cpm_fn name git_url)" in output
    assert (
        'cpm_fn("fmt" "https://github.com/fmtlib/fmt.git" GIT_TAG "10.0.0")' in output
    )


def _render_default(cpm_fn: str = "project_add_cpm_dependency") -> str:
    return render_cmakelists(
        default_project_config(),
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
    assert constants.CPM_BOOTSTRAP_MARKER in rendered[helper:]
    assert "releases/latest/download" not in rendered


def test_render_cmakelists_pins_and_verifies_cpm():
    rendered = _render_default()

    assert constants.CPM_URL in rendered
    assert 'file(SHA256 "${_cpm_download}" _cpm_download_hash)' in rendered
    assert constants.CPM_SHA256 in rendered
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


def test_render_cmakelists_substitutes_every_token():
    rendered = _render_default()

    assert "@" not in rendered
