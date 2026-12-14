"""Primitive validators and CMake text escaping/token checks."""

from typing import Literal, Optional, Sequence

from .console import error
from .types import ListValidationResult, StringValidationResult


def validate_non_empty_string(
    value: object, field_name: str
) -> StringValidationResult:
    """Validate value is a non-empty string.

    Returns (0, stripped_string) if valid, (0, None) if value is None,
    or (1, None) if invalid with error message printed.
    """
    if value is None:
        return (0, None)
    if isinstance(value, str) and value.strip():
        return (0, value.strip())
    error(f"config {field_name} must be a non-empty string")
    return (1, None)


def validate_string_list(
    value: object, field_name: str, allow_empty: bool = True
) -> ListValidationResult:
    """Validate value is a list of non-empty strings.

    Returns (0, list) if valid, (0, None) if value is None,
    or (1, None) if invalid. Does NOT strip strings.
    """
    if value is None:
        return (0, None)
    if not isinstance(value, list):
        error(f"config {field_name} must be a list of strings")
        return (1, None)
    normalized: list[str] = []
    for entry in value:
        if not isinstance(entry, str) or not entry.strip():
            error(f"config {field_name} must be a list of non-empty strings")
            return (1, None)
        normalized.append(entry)
    if not normalized and not allow_empty:
        error(f"config {field_name} must not be empty")
        return (1, None)
    return (0, normalized)


def validate_standard(
    value: object, field_name: str, allow_none: bool = False
) -> StringValidationResult:
    """Validate C/C++ standard (string, int, or None)."""
    if value is None:
        if allow_none:
            return (0, None)
        error(f"config {field_name} must be a string or integer")
        return (1, None)
    if isinstance(value, int):
        return (0, str(value))
    if isinstance(value, str) and value.strip():
        return (0, value.strip())
    error(f"config {field_name} must be a string or integer")
    return (1, None)


def validate_optional_string(value: object, field_name: str) -> StringValidationResult:
    """Validate value is a string (may be empty). Does NOT strip."""
    if value is None:
        return (0, None)
    if isinstance(value, str):
        return (0, value)
    error(f"config {field_name} must be a string")
    return (1, None)


def cmake_token_problem(value: str) -> Optional[str]:
    """Return a problem description for values emitted into bare CMake positions."""
    for char in ('"', ";", "\n", "\r"):
        if char in value:
            return f"must not contain {char!r}"
    return None


def validate_cmake_token(value: str, field_name: str) -> StringValidationResult:
    problem = cmake_token_problem(value)
    if problem:
        error(f"config {field_name} {problem}")
        return (1, None)
    return (0, value)


def cli_token_problem(values: Sequence[str]) -> Optional[str]:
    for value in values:
        if not value.strip():
            return "entries must not be empty"
        problem = cmake_token_problem(value)
        if problem:
            return f"{value!r} {problem}"
    return None


def cmake_escape(value: str) -> str:
    value = value.replace("\\", "\\\\").replace('"', '\\"')
    value = value.replace("$", "\\$")
    value = value.replace(";", "\\;")
    value = value.replace("#", "\\#")
    return value


BARE_STRING_FIELDS: tuple[
    Literal["min_cmake", "c_standard", "cxx_standard", "main_target"], ...
] = ("min_cmake", "c_standard", "cxx_standard", "main_target")

BARE_LIST_FIELDS: tuple[
    Literal[
        "languages",
        "main_sources",
        "include_dirs",
        "definitions",
        "compile_options",
        "link_libraries",
    ],
    ...,
] = (
    "languages",
    "main_sources",
    "include_dirs",
    "definitions",
    "compile_options",
    "link_libraries",
)

ALLOWED_DEPENDENCY_TYPES = ("header", "static")
