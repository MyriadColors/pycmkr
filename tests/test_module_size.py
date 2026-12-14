"""Layout policy: module size ceiling and CMake template ownership."""

from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src" / "pycmkr"
MAX_MODULE_LINES = 500
CMAKE_MARKERS = ("cmake_minimum_required(", "function(")


def test_modules_stay_within_line_budget():
    oversized: dict[str, int] = {}
    for path in sorted(SRC.rglob("*.py")):
        count = len(path.read_text(encoding="utf-8").splitlines())
        if count > MAX_MODULE_LINES:
            oversized[str(path.relative_to(SRC))] = count

    assert oversized == {}


def test_cmake_text_lives_only_in_templates():
    offenders: list[str] = []
    for path in sorted(SRC.rglob("*.py")):
        text = path.read_text(encoding="utf-8")
        for marker in CMAKE_MARKERS:
            if marker in text:
                offenders.append(f"{path.relative_to(SRC)}: {marker}")

    assert offenders == []


def test_templates_directory_is_packaged_with_the_module():
    templates = SRC / "templates"
    expected = {
        "CMakeLists.txt.in",
        "cpm_bootstrap.cmake.in",
        "cpm_helper_signature.in",
        "legacy_cpm_bootstrap.cmake",
    }

    assert templates.is_dir()
    assert {path.name for path in templates.iterdir()} == expected
