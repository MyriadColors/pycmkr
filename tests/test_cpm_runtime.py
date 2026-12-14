import hashlib
import os
import subprocess
from pathlib import Path

import pytest

from pycmkr.config import default_project_config
from pycmkr.render import render_cmakelists


STUB_CPM = """\
message(STATUS "pycmkr test stub CPM")
function(CPMAddPackage)
  cmake_parse_arguments(STUB "DOWNLOAD_ONLY" "NAME;GIT_REPOSITORY;GIT_TAG" "" ${ARGN})
  if(NOT STUB_NAME)
    message(FATAL_ERROR "stub CPMAddPackage: NAME is required")
  endif()
  if(NOT PYCMKR_TEST_STUB_SOURCE)
    set(PYCMKR_TEST_STUB_SOURCE "${CMAKE_CURRENT_LIST_DIR}/stub-src")
  endif()
  set(${STUB_NAME}_ADDED TRUE PARENT_SCOPE)
  set(${STUB_NAME}_SOURCE_DIR "${PYCMKR_TEST_STUB_SOURCE}" PARENT_SCOPE)
endfunction()
"""


def _write_project(tmp_path: Path) -> Path:
    project = default_project_config()
    project["name"] = "CpmProbe"
    root = tmp_path / "project"
    root.mkdir()
    (root / "main.c").write_text("int main(void) { return 0; }\n", encoding="utf-8")
    (root / "dependencies.cmake").write_text(
        'project_add_cpm_dependency("stub" "https://example.invalid/stub.git")\n',
        encoding="utf-8",
    )
    (root / "CMakeLists.txt").write_text(
        render_cmakelists(
            project,
            Path("dependencies.cmake"),
            False,
            "project_add_local_dependency",
            "project_add_fetch_dependency",
            "project_add_cpm_dependency",
        ),
        encoding="utf-8",
    )
    return root


def _write_stub(tmp_path: Path) -> tuple[Path, Path, str]:
    stub = tmp_path / "stub" / "CPM.cmake"
    stub.parent.mkdir()
    stub.write_text(STUB_CPM, encoding="utf-8")
    digest = hashlib.sha256(stub.read_bytes()).hexdigest()
    return stub, tmp_path / "supplied", digest


def _configure(
    tmp_path: Path,
    root: Path,
    stub: Path,
    sha256: str,
) -> tuple[subprocess.CompletedProcess[str], Path]:
    xdg = tmp_path / "xdg"
    result = subprocess.run(
        [
            "cmake",
            "-S",
            str(root),
            "-B",
            str(tmp_path / "build"),
            "-G",
            "Ninja",
            f"-DCPM_URL=file://{stub}",
            f"-DCPM_SHA256={sha256}",
            f"-DPYCMKR_TEST_STUB_SOURCE={tmp_path / 'supplied'}",
        ],
        check=False,
        capture_output=True,
        text=True,
        env={**os.environ, "XDG_CACHE_HOME": str(xdg)},
    )
    return result, xdg / "CPM" / "CPM.cmake"


@pytest.mark.integration
def test_cpm_bootstrap_downloads_verifies_and_caches(tmp_path):
    root = _write_project(tmp_path)
    stub, source_dir, digest = _write_stub(tmp_path)
    (source_dir / "src").mkdir(parents=True)
    (source_dir / "src" / "stub.c").write_text(
        "int stub_value(void) { return 1; }\n", encoding="utf-8"
    )
    (source_dir / "include").mkdir()
    (source_dir / "include" / "stub.h").write_text(
        "int stub_value(void);\n", encoding="utf-8"
    )
    (source_dir / "tests").mkdir()
    (source_dir / "tests" / "test_stub.c").write_text(
        "int stub_test(void) { return 0; }\n", encoding="utf-8"
    )

    result, cached = _configure(tmp_path, root, stub, digest)

    assert result.returncode == 0, result.stderr
    assert cached.exists()
    assert cached.read_bytes() == stub.read_bytes()
    ninja = (tmp_path / "build" / "build.ninja").read_text(encoding="utf-8")
    assert "src/stub.c" in ninja
    assert "tests/test_stub.c" not in ninja


@pytest.mark.integration
def test_cpm_bootstrap_rejects_bad_hash_and_leaves_nothing_behind(tmp_path):
    root = _write_project(tmp_path)
    stub, _source_dir, _digest = _write_stub(tmp_path)

    result, cached = _configure(tmp_path, root, stub, "0" * 64)

    assert result.returncode != 0
    combined = result.stdout + result.stderr
    assert "Failed to fetch CPM.cmake" in combined
    assert "checksum mismatch" in combined
    assert not cached.exists()
    assert not cached.with_name("CPM.cmake.download").exists()
