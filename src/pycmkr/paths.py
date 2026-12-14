"""Filesystem path helpers."""

import os
from pathlib import Path
from typing import Tuple

from .types import PathLike


def normalize_path_spelling(path: PathLike) -> str:
    return os.path.normcase(os.path.normpath(str(path)))


def resolve_path(path: PathLike) -> Path:
    try:
        return Path(path).resolve()
    except OSError:
        return Path(path).absolute()


def expand_and_normalize(path: PathLike, base_dir: Path) -> Tuple[Path, bool]:
    candidate = Path(path).expanduser()
    if candidate.is_absolute():
        return candidate, True
    return base_dir / candidate, False


def realpath_with_missing(path: PathLike) -> Path:
    path = Path(path)
    missing_parts: list[str] = []
    current = path
    while not current.exists():
        missing_parts.append(current.name)
        parent = current.parent
        if parent == current:
            break
        current = parent
    real_parent = resolve_path(current)
    for name in reversed(missing_parts):
        real_parent = real_parent / name
    return real_parent


def path_is_within(child: Path, parent: Path) -> bool:
    try:
        child.relative_to(parent)
        return True
    except ValueError:
        return False


def cmake_path(path: Path) -> str:
    return path.as_posix()
