"""Tests for filesystem path helpers."""

from pathlib import Path

from pycmkr.paths import (
    cmake_path,
    normalize_path_spelling,
    path_is_within,
    realpath_with_missing,
    resolve_path,
)


def test_realpath_with_missing_resolves_existing_prefix(tmp_path):
    real_root = tmp_path / "root"
    real_root.mkdir()
    missing = real_root / "a" / "b" / "c.txt"

    resolved = realpath_with_missing(missing)

    assert resolved == resolve_path(real_root) / "a" / "b" / "c.txt"


def test_realpath_with_missing_handles_existing_path(tmp_path):
    existing = tmp_path / "file.txt"
    existing.write_text("", encoding="utf-8")

    assert realpath_with_missing(existing) == resolve_path(existing)


def test_path_is_within(tmp_path):
    root = tmp_path / "root"
    child = root / "child"
    sibling = tmp_path / "sibling"

    assert path_is_within(child, root) is True
    assert path_is_within(root, root) is True
    assert path_is_within(sibling, root) is False


def test_normalize_path_spelling_is_idempotent():
    raw = Path("some") / "path" / ".." / "path"

    assert normalize_path_spelling(normalize_path_spelling(raw)) == (
        normalize_path_spelling(raw)
    )


def test_cmake_path_uses_forward_slashes():
    assert cmake_path(Path("deps") / "custom.cmake") == "deps/custom.cmake"
