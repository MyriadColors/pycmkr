"""Small, guarded file-writing helpers."""

from pathlib import Path

from .console import error


def write_text_file(path: Path, contents: str) -> int:
    """Write UTF-8 text to a file, creating parent dirs as needed."""
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(contents, encoding="utf-8")
    except OSError as exc:
        error(f"failed to write {path}: {exc}")
        return 1
    return 0


def append_line(path: Path, line: str) -> int:
    """Append one line to a file, creating it and preserving a trailing newline."""
    try:
        existing = path.read_bytes() if path.exists() else b""
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as handle:
            if existing and not existing.endswith(b"\n"):
                handle.write("\n")
            handle.write(line + "\n")
    except OSError as exc:
        error(f"failed to update {path}: {exc}")
        return 1
    return 0
