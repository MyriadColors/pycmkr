import os
import shutil
import subprocess
import sys
from pathlib import Path
import pytest


def _copy_fixture(tmp_path: Path) -> tuple[Path, Path]:
    root = Path(__file__).resolve().parents[1]
    fixture_dir = root / "tests" / "fixtures" / "minimal_project"
    project_dir = tmp_path / "minimal_project"
    shutil.copytree(fixture_dir, project_dir)
    return root, project_dir


@pytest.mark.integration
def test_cli_test_command(tmp_path):
    root, project_dir = _copy_fixture(tmp_path)

    result = subprocess.run(
        [sys.executable, str(root / "main.py"), "test"],
        cwd=project_dir,
        check=False,
    )

    assert result.returncode == 0


@pytest.mark.integration
def test_cli_build_command(tmp_path):
    root, project_dir = _copy_fixture(tmp_path)

    result = subprocess.run(
        [sys.executable, str(root / "main.py"), "build"],
        cwd=project_dir,
        check=False,
    )

    exe_name = "main.exe" if os.name == "nt" else "main"
    exe_path = project_dir / "build" / exe_name
    assert result.returncode == 0
    assert exe_path.exists()


@pytest.mark.integration
def test_cli_run_command(tmp_path):
    root, project_dir = _copy_fixture(tmp_path)

    result = subprocess.run(
        [sys.executable, str(root / "main.py"), "run"],
        cwd=project_dir,
        check=False,
        capture_output=True,
        text=True,
    )

    assert result.returncode == 0
    assert "Hello from MinimalProject." in result.stdout


@pytest.mark.integration
def test_generated_project_builds_without_cpm_dependencies(tmp_path):
    root = Path(__file__).resolve().parents[1]
    project_dir = tmp_path / "GeneratedProject"

    init = subprocess.run(
        [sys.executable, str(root / "main.py"), "init", str(project_dir)],
        check=False,
        capture_output=True,
        text=True,
    )
    assert init.returncode == 0, init.stderr

    cmake = (project_dir / "CMakeLists.txt").read_text(encoding="utf-8")
    header = cmake.split("function(", 1)[0]
    assert "file(DOWNLOAD" not in header
    assert "CPMAddPackage" not in header

    build = subprocess.run(
        [sys.executable, str(root / "main.py"), "build"],
        cwd=project_dir,
        check=False,
        capture_output=True,
        text=True,
    )

    exe_name = "main.exe" if os.name == "nt" else "main"
    assert build.returncode == 0, build.stderr
    assert (project_dir / "build" / exe_name).exists()


@pytest.mark.integration
def test_cli_all_command(tmp_path):
    root, project_dir = _copy_fixture(tmp_path)

    result = subprocess.run(
        [sys.executable, str(root / "main.py"), "all"],
        cwd=project_dir,
        check=False,
        capture_output=True,
        text=True,
    )

    assert result.returncode == 0
    assert "Hello from MinimalProject." in result.stdout
