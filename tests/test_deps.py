"""Tests for the dependencies.cmake manifest and dependency commands."""

import json
import sys
from pathlib import Path

from pycmkr import cli, deps
from pycmkr.config import BuildConfigManager
from pycmkr.constants import CPM_BOOTSTRAP_MARKER
from pycmkr.deps import (
    add_cpm_dependency,
    add_dependency,
    dependency_call_line,
    dependency_exists,
    ensure_dependency_file,
    manifest_header,
)
from support import make_manager


def test_manifest_header_is_the_created_file(tmp_path):
    manager = make_manager(tmp_path, tmp_path / "dependencies.cmake")

    assert ensure_dependency_file(manager) == 0
    contents = (tmp_path / "dependencies.cmake").read_text(encoding="utf-8")

    assert contents == "\n".join(manifest_header(manager)) + "\n"


def test_dependency_call_line_escapes_values():
    line = dependency_call_line(
        "fmt",
        "https://github.com/fmtlib/fmt.git",
        {"git_tag": 'v1"0', "include_dirs": ["inc;lude"]},
        "project_add_cpm_dependency",
    )

    assert line == (
        'project_add_cpm_dependency("fmt" "https://github.com/fmtlib/fmt.git" '
        'GIT_TAG "v1\\"0" INCLUDE_DIRS "inc\\;lude")'
    )


def test_dependency_call_line_matches_cpm_append(tmp_path):
    dependency_file = tmp_path / "dependencies.cmake"
    manager = make_manager(tmp_path, dependency_file)
    url = "https://github.com/fmtlib/fmt.git"

    assert (
        add_cpm_dependency(
            manager,
            "fmt",
            url,
            git_tag="10.0.0",
            lib_type="static",
            include_dirs=["include"],
        )
        == 0
    )

    appended = dependency_file.read_text(encoding="utf-8").splitlines()[-1]
    expected = dependency_call_line(
        "fmt",
        url,
        {"git_tag": "10.0.0", "type": "static", "include_dirs": ["include"]},
        "project_add_cpm_dependency",
    )

    assert appended == expected


def test_dependency_exists_ignores_comments_and_matches(tmp_path):
    deps_path = tmp_path / "dependencies.cmake"
    manager = BuildConfigManager()
    manager.dependency_file = deps_path
    manager.dependency_local_function = "local_dep"
    manager.dependency_fetch_function = "fetch_dep"

    deps_path.write_text('# local_dep("raylib")\n', encoding="utf-8")

    assert dependency_exists("raylib", manager) is False

    deps_path.write_text('local_dep("raylib")\n', encoding="utf-8")

    assert dependency_exists("raylib", manager) is True

    deps_path.write_text(
        'fetch_dep("raylib", "https://example.com/raylib.git")\n', encoding="utf-8"
    )

    assert dependency_exists("raylib", manager) is True


def test_add_dependency_rejects_newlines():
    manager = BuildConfigManager()
    assert add_dependency(manager, "bad\nname", None) == 2
    assert (
        add_dependency(manager, "raylib", "https://example.com/\nraylib.git") == 2
    )


def test_add_dependency_rejects_malformed_url(tmp_path):
    manager = make_manager(tmp_path, tmp_path / "dependencies.cmake")
    manager.build_dir = tmp_path / "build"
    manager.dependency_fetch_function = "fetch_dep"

    result = add_dependency(manager, "test", "https://github.com/user")
    assert result == 2


def test_add_dependency_with_tag_parameter(tmp_path):
    manager = make_manager(tmp_path, tmp_path / "dependencies.cmake")
    manager.build_dir = tmp_path / "build"
    manager.dependency_fetch_function = "fetch_dep"

    result = add_dependency(
        manager, "test", "https://github.com/user/repo.git", git_tag="v1.0.0"
    )
    assert result == 0

    deps_file = tmp_path / "dependencies.cmake"
    assert deps_file.exists()
    content = deps_file.read_text(encoding="utf-8")
    assert 'fetch_dep("test" "https://github.com/user/repo.git" "v1.0.0")' in content


def test_add_dependency_rejects_tag_with_semicolon():
    result = add_dependency(
        BuildConfigManager(),
        "test",
        "https://github.com/user/repo.git",
        "v1.0;rm",
    )
    assert result == 2


def test_add_dependency_rejects_tag_with_hash():
    result = add_dependency(
        BuildConfigManager(),
        "test",
        "https://github.com/user/repo.git",
        "v1.0#evil",
    )
    assert result == 2


def test_add_dependency_rejects_tag_with_quote():
    result = add_dependency(
        BuildConfigManager(),
        "test",
        "https://github.com/user/repo.git",
        'v1.0"evil',
    )
    assert result == 2


def test_add_dependency_rejects_unsafe_name():
    manager = BuildConfigManager()
    assert add_dependency(manager, "bad name", None) == 2
    assert add_dependency(manager, 'bad"name', None) == 2


def test_add_dependency_appends_newline_to_file_without_trailing_newline(tmp_path):
    dependency_file = tmp_path / "dependencies.cmake"
    dependency_file.write_text(
        'project_add_local_dependency("raylib")', encoding="utf-8"
    )
    manager = make_manager(tmp_path, dependency_file)

    assert add_dependency(manager, "fmt", "https://github.com/fmtlib/fmt.git") == 0

    lines = dependency_file.read_text(encoding="utf-8").splitlines()
    assert lines[0] == 'project_add_local_dependency("raylib")'
    assert (
        lines[1]
        == 'project_add_fetch_dependency("fmt" "https://github.com/fmtlib/fmt.git")'
    )


def test_add_dependency_propagates_dependency_file_failure(tmp_path, monkeypatch):
    manager = make_manager(tmp_path, tmp_path / "dependencies.cmake")
    monkeypatch.setattr(deps, "write_text_file", lambda path, contents: 1)

    assert add_dependency(manager, "fmt", "https://github.com/fmtlib/fmt.git") == 1


def test_add_dependency_uses_configured_dependency_file(tmp_path, monkeypatch):
    (tmp_path / "deps").mkdir()
    (tmp_path / "build_config.json").write_text(
        json.dumps({"dependency_file": "deps/custom.cmake"}), encoding="utf-8"
    )
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        sys,
        "argv",
        ["pycmkr", "adddep", "raylib", "https://github.com/raysan5/raylib.git"],
    )

    assert cli.main() == 0

    contents = (tmp_path / "deps" / "custom.cmake").read_text(encoding="utf-8")
    assert (
        'project_add_fetch_dependency("raylib" "https://github.com/raysan5/raylib.git")'
        in contents
    )


def test_add_dependency_honours_config_option(tmp_path, monkeypatch):
    project_dir = tmp_path / "project"
    project_dir.mkdir()
    config_path = project_dir / "custom.json"
    config_path.write_text(json.dumps({"dependency_file": "deps.cmake"}), encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "pycmkr",
            "adddep",
            "raylib",
            "https://github.com/raysan5/raylib.git",
            "--config",
            str(config_path),
        ],
    )

    assert cli.main() == 0
    assert (project_dir / "deps.cmake").exists()


def test_add_cpm_dependency_rejects_unknown_type(tmp_path):
    manager = make_manager(tmp_path, tmp_path / "dependencies.cmake")

    result = add_cpm_dependency(
        manager, "json", "https://github.com/nlohmann/json.git", lib_type="bogus"
    )

    assert result == 2
    assert not (tmp_path / "dependencies.cmake").exists()


def test_add_cpm_dependency_rejects_unknown_source(tmp_path):
    manager = make_manager(tmp_path, tmp_path / "dependencies.cmake")

    assert add_cpm_dependency(manager, "mylib", "local/path") == 2


def test_add_cpm_dependency_accepts_existing_local_path(tmp_path):
    library = tmp_path / "vendor" / "mylib"
    library.mkdir(parents=True)
    manager = make_manager(tmp_path, tmp_path / "dependencies.cmake")

    assert add_cpm_dependency(manager, "mylib", str(library)) == 0
    contents = (tmp_path / "dependencies.cmake").read_text(encoding="utf-8")
    assert f'project_add_cpm_dependency("mylib" "{library}")' in contents


def test_add_cpm_dependency_is_idempotent(tmp_path):
    manager = make_manager(tmp_path, tmp_path / "dependencies.cmake")
    url = "https://github.com/nlohmann/json.git"

    assert add_cpm_dependency(manager, "json", url) == 0
    first = (tmp_path / "dependencies.cmake").read_text(encoding="utf-8")
    assert add_cpm_dependency(manager, "json", url) == 0
    second = (tmp_path / "dependencies.cmake").read_text(encoding="utf-8")

    assert first == second
    assert second.count('project_add_cpm_dependency("json"') == 1


def test_add_cpm_dependency_file_update(tmp_path):
    dep_file = tmp_path / "dependencies.cmake"
    manager = make_manager(tmp_path, dep_file)

    res = add_cpm_dependency(
        manager, "mylib", "https://github.com/user/mylib.git", git_tag="v1.0"
    )
    assert res == 0

    contents = dep_file.read_text()
    assert (
        'project_add_cpm_dependency("mylib" "https://github.com/user/mylib.git" GIT_TAG "v1.0")'
        in contents
    )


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


def test_cpm_add_migrates_legacy_bootstrap_once(tmp_path):
    project_dir = tmp_path / "project"
    project_dir.mkdir()
    cmake_path = project_dir / "CMakeLists.txt"
    cmake_path.write_text(LEGACY_CMAKELISTS, encoding="utf-8")
    manager = make_manager(project_dir, project_dir / "dependencies.cmake")

    assert (
        add_cpm_dependency(manager, "json", "https://github.com/nlohmann/json.git") == 0
    )

    migrated = cmake_path.read_text(encoding="utf-8")
    assert "releases/latest/download" not in migrated
    helper = migrated.index("function(project_add_cpm_dependency name git_url)\n")
    marker = migrated.index(CPM_BOOTSTRAP_MARKER)
    assert marker > helper
    assert migrated[helper:marker].count("\n") == 1
    assert 'include("${CMAKE_SOURCE_DIR}/dependencies.cmake" OPTIONAL)' in migrated
    dependency_file = project_dir / "dependencies.cmake"
    assert (
        'project_add_cpm_dependency("json" "https://github.com/nlohmann/json.git")'
        in dependency_file.read_text(encoding="utf-8")
    )

    snapshot = cmake_path.read_bytes()
    assert add_cpm_dependency(manager, "fmt", "https://github.com/fmtlib/fmt.git") == 0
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
    manager = make_manager(project_dir, project_dir / "dependencies.cmake")

    assert add_cpm_dependency(manager, "json", "https://github.com/nlohmann/json.git") == 0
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
    manager = make_manager(project_dir, dependency_file)

    assert add_cpm_dependency(manager, "json", "https://github.com/nlohmann/json.git") == 0

    migrated = cmake_path.read_text(encoding="utf-8")
    assert CPM_BOOTSTRAP_MARKER in migrated
    assert "releases/latest/download" not in migrated
