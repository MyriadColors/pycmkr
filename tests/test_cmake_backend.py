"""Tests for the CMake backend and runner helpers."""

import os
import shutil
from pathlib import Path

from pycmkr import cmake_backend
from pycmkr.cmake_backend import (
    clean_build_dir,
    ensure_configured,
    resolve_generator,
    run_executable,
    run_tests,
)
from pycmkr.constants import CMAKE_CACHE_FILE_NAME
from support import make_resolved_config


def test_run_tests_build_and_execute(tmp_path, monkeypatch):
    build_dir = tmp_path / "build"
    build_dir.mkdir()
    target = "unit_tests"
    test_name = f"{target}.exe" if os.name == "nt" else target
    test_path = build_dir / test_name
    test_path.write_text("", encoding="utf-8")

    calls = {"build": [], "run": []}

    def fake_build(config, target_name):
        calls["build"].append(target_name)
        return 0

    def fake_run(cmd, cwd=None, env=None):
        calls["run"].append(cmd)
        return 0

    monkeypatch.setattr(cmake_backend, "cmake_build_target", fake_build)
    monkeypatch.setattr(cmake_backend, "run_cmd", fake_run)

    config = make_resolved_config(build_dir)

    result = run_tests(config, [target])

    assert result == 0
    assert calls["build"] == [target]
    assert calls["run"] == [[str(test_path)]]


def test_run_executable_missing_exits(tmp_path):
    config = make_resolved_config(tmp_path)

    result = run_executable(config, [])

    assert result == 1


def test_ensure_configured_reconfigures_without_cache(tmp_path, monkeypatch):
    build_dir = tmp_path / "build"
    build_dir.mkdir()
    config = make_resolved_config(build_dir)
    calls = []

    def fake_configure(resolved_config, compiler=None):
        calls.append((resolved_config, compiler))
        return 0

    monkeypatch.setattr(cmake_backend, "cmake_configure", fake_configure)

    assert ensure_configured(config) == 0
    assert len(calls) == 1


def test_ensure_configured_skips_configure_with_cache(tmp_path, monkeypatch):
    build_dir = tmp_path / "build"
    build_dir.mkdir()
    (build_dir / CMAKE_CACHE_FILE_NAME).write_text("", encoding="utf-8")
    config = make_resolved_config(build_dir)
    calls = []

    def fake_configure(resolved_config, compiler=None):
        calls.append(compiler)
        return 0

    monkeypatch.setattr(cmake_backend, "cmake_configure", fake_configure)

    assert ensure_configured(config) == 0
    assert calls == []


def test_missing_ninja_is_an_error(monkeypatch, capsys):
    def fake_which(name):
        return None

    monkeypatch.setattr(shutil, "which", fake_which)
    monkeypatch.setattr(cmake_backend, "is_windows", lambda: False)

    status, generator = resolve_generator()

    assert status == 1
    assert generator is None
    assert "ninja not found" in capsys.readouterr().err


def test_missing_ninja_falls_back_on_windows(monkeypatch):
    def fake_which(name):
        return None

    monkeypatch.setattr(shutil, "which", fake_which)
    monkeypatch.setattr(cmake_backend, "is_windows", lambda: True)

    status, generator = resolve_generator()

    assert status == 0
    assert generator is None


def test_clean_reports_rmtree_failure(tmp_path, monkeypatch, capsys):
    build_dir = tmp_path / "build"
    build_dir.mkdir()
    config = make_resolved_config(build_dir)

    def fake_rmtree(path):
        raise OSError("permission denied")

    monkeypatch.setattr(shutil, "rmtree", fake_rmtree)

    assert clean_build_dir(config) == 1
    assert "failed to remove" in capsys.readouterr().err


def test_clean_removes_build_dir(tmp_path):
    build_dir = tmp_path / "build"
    build_dir.mkdir()
    (build_dir / "artifact").write_text("", encoding="utf-8")
    config = make_resolved_config(build_dir)

    assert clean_build_dir(config) == 0
    assert not build_dir.exists()


def test_clean_refuses_to_delete_project_root(tmp_path):
    config = make_resolved_config(tmp_path)
    config["project_root"] = tmp_path

    assert clean_build_dir(config) == 1
    assert tmp_path.exists()


def test_find_executable_path_uses_build_dir(tmp_path):
    target = "app"
    exe_name = f"{target}.exe" if os.name == "nt" else target
    (tmp_path / exe_name).write_text("", encoding="utf-8")

    assert cmake_backend.find_executable_path(tmp_path, target) == tmp_path / exe_name


def test_normalize_compiler_path_handles_missing_tool():
    normalized, exists = cmake_backend.normalize_compiler_path("pycmkr-not-a-compiler")

    assert normalized is not None
    assert exists is False
    assert Path(normalized).name == "pycmkr-not-a-compiler"
