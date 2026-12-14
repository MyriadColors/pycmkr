"""Project and dependency schema validation."""

from typing import Mapping, Optional

from .console import error
from .types import (
    DependencyConfig,
    ProjectConfigOverrides,
    ProjectTestTarget,
    ProjectValidationResult,
    TestTargetValidationResult,
)
from .validators import (
    ALLOWED_DEPENDENCY_TYPES,
    BARE_LIST_FIELDS,
    BARE_STRING_FIELDS,
    validate_cmake_token,
    validate_non_empty_string,
    validate_optional_string,
    validate_standard,
    validate_string_list,
)


def validate_renderable_values(project: Mapping[str, object]) -> int:
    """Reject values that would break CMake syntax when emitted without quotes."""
    for field in BARE_STRING_FIELDS:
        value = project.get(field)
        if isinstance(value, str):
            result, _ = validate_cmake_token(value, f"project.{field}")
            if result:
                return 1

    for field in BARE_LIST_FIELDS:
        values = project.get(field)
        if not isinstance(values, list):
            continue
        for index, value in enumerate(values):
            if not isinstance(value, str):
                continue
            result, _ = validate_cmake_token(value, f"project.{field}[{index}]")
            if result:
                return 1

    test_targets = project.get("test_targets")
    if isinstance(test_targets, list):
        for index, entry in enumerate(test_targets):
            if not isinstance(entry, dict):
                continue
            name = entry.get("name")
            if isinstance(name, str):
                result, _ = validate_cmake_token(
                    name, f"project.test_targets[{index}].name"
                )
                if result:
                    return 1
            sources = entry.get("sources")
            if not isinstance(sources, list):
                continue
            for source_index, source in enumerate(sources):
                if not isinstance(source, str):
                    continue
                result, _ = validate_cmake_token(
                    source, f"project.test_targets[{index}].sources[{source_index}]"
                )
                if result:
                    return 1

    extra_lines = project.get("extra_cmake_lines")
    if isinstance(extra_lines, list):
        for index, line in enumerate(extra_lines):
            if isinstance(line, str) and ("\n" in line or "\r" in line):
                error(
                    f"config project.extra_cmake_lines[{index}] must be a single line"
                )
                return 1

    return 0


def validate_test_target(entry: object, index: int) -> TestTargetValidationResult:
    """Validate a single test target entry from config."""
    if not isinstance(entry, dict):
        error("config project.test_targets entries must be objects")
        return (1, None)
    entry_dict: dict[str, object] = entry
    name = entry_dict.get("name")
    if not isinstance(name, str) or not name:
        error(f"config project.test_targets[{index}].name must be a non-empty string")
        return (1, None)
    sources = entry_dict.get("sources")
    if sources is None:
        error(f"config project.test_targets[{index}].sources is required")
        return (1, None)
    result, validated_sources = validate_string_list(
        sources, f"project.test_targets[{index}].sources", allow_empty=False
    )
    if result or validated_sources is None:
        return (1, None)
    return (0, {"name": name, "sources": validated_sources})


def validate_dependencies(
    dependencies: object,
) -> tuple[int, Optional[dict[str, DependencyConfig]]]:
    """Validate the init-time `project.dependencies` schema.

    These entries are only read by ``init``, which writes them into
    ``dependencies.cmake``; the manifest owns the dependency list afterwards.
    """
    if dependencies is None:
        return (0, None)
    if not isinstance(dependencies, dict):
        error("config project.dependencies must be an object")
        return (1, None)

    dependencies_dict: dict[str, object] = dependencies
    normalized: dict[str, DependencyConfig] = {}
    for name, config in dependencies_dict.items():
        if not name:
            error("dependency name must be a non-empty string")
            return (1, None)
        if not isinstance(config, dict):
            error(f"dependency {name} config must be an object")
            return (1, None)

        config_dict: dict[str, object] = config
        dep_norm: DependencyConfig = {}

        # Strings
        for field in [
            "git_url",
            "git_tag",
            "type",
            "binary_url",
            "include_url",
            "include_subdir",
        ]:
            val = config_dict.get(field)
            res, valid = validate_optional_string(val, f"dependencies.{name}.{field}")
            if res:
                return (1, None)
            if valid is not None:
                dep_norm[field] = valid

        # String lists
        for field in ["include_dirs", "sources", "compile_options", "definitions"]:
            val = config_dict.get(field)
            res, valid_list = validate_string_list(
                val, f"dependencies.{name}.{field}"
            )
            if res:
                return (1, None)
            if valid_list is not None:
                dep_norm[field] = valid_list

        dep_type = dep_norm.get("type")
        if dep_type is not None and dep_type not in ALLOWED_DEPENDENCY_TYPES:
            error(
                f"dependencies.{name}.type must be one of: "
                + ", ".join(ALLOWED_DEPENDENCY_TYPES)
            )
            return (1, None)

        # Reserved for future binary-download support; validated but unused.
        binary_urls = config_dict.get("binary_urls")
        if binary_urls is not None:
            if not isinstance(binary_urls, dict):
                error(f"dependencies.{name}.binary_urls must be an object")
                return (1, None)
            binary_urls_dict: dict[str, object] = binary_urls
            norm_urls: dict[str, str] = {}
            for key, url_value in binary_urls_dict.items():
                if not isinstance(url_value, str):
                    error(f"dependencies.{name}.binary_urls values must be strings")
                    return (1, None)
                norm_urls[key] = url_value
            dep_norm["binary_urls"] = norm_urls

        normalized[name] = dep_norm

    return (0, normalized)


def apply_string_list_field(
    project: Mapping[str, object],
    normalized: ProjectConfigOverrides,
    key: str,
    field_name: str,
    allow_empty: bool = True,
) -> int:
    value = project.get(key)
    result, validated_list = validate_string_list(
        value, field_name, allow_empty=allow_empty
    )
    if result:
        return 1
    if validated_list is not None:
        normalized[key] = validated_list
    return 0


def apply_optional_string_list_field(
    project: Mapping[str, object],
    normalized: ProjectConfigOverrides,
    key: str,
    field_name: str,
) -> int:
    value = project.get(key)
    if value is None:
        return 0
    if not isinstance(value, list):
        error(f"config {field_name} must be a list of strings")
        return 1
    normalized_list: list[str] = []
    for entry in value:
        result, validated = validate_optional_string(entry, field_name)
        if result:
            return 1
        if validated is not None:
            normalized_list.append(validated)
    normalized[key] = normalized_list
    return 0


def validate_and_normalize_project(
    project: Mapping[str, object],
) -> ProjectValidationResult:
    """Validate and normalize project configuration."""
    normalized: ProjectConfigOverrides = {}

    name = project.get("name")
    result, validated = validate_non_empty_string(name, "project.name")
    if result:
        return (1, {})
    if validated is not None:
        normalized["name"] = validated

    languages = project.get("languages")
    result, validated_list = validate_string_list(
        languages, "project.languages", allow_empty=False
    )
    if result:
        return (1, {})
    if validated_list is not None:
        normalized["languages"] = validated_list

    min_cmake = project.get("min_cmake")
    if min_cmake is not None:
        result, validated = validate_standard(
            min_cmake, "project.min_cmake", allow_none=False
        )
        if result or validated is None:
            return (1, {})
        normalized["min_cmake"] = validated

    c_standard = project.get("c_standard")
    if "c_standard" in project:
        result, validated = validate_standard(
            c_standard, "project.c_standard", allow_none=True
        )
        if result:
            return (1, {})
        normalized["c_standard"] = validated

    cxx_standard = project.get("cxx_standard")
    if "cxx_standard" in project:
        result, validated = validate_standard(
            cxx_standard, "project.cxx_standard", allow_none=True
        )
        if result:
            return (1, {})
        normalized["cxx_standard"] = validated

    main_target = project.get("main_target")
    result, validated = validate_non_empty_string(main_target, "project.main_target")
    if result:
        return (1, {})
    if validated is not None:
        normalized["main_target"] = validated

    result = apply_string_list_field(
        project,
        normalized,
        "main_sources",
        "project.main_sources",
        allow_empty=False,
    )
    if result:
        return (1, {})

    test_targets = project.get("test_targets")
    if test_targets is not None:
        if not isinstance(test_targets, list):
            error("config project.test_targets must be a list of objects")
            return (1, {})
        normalized_tests: list[ProjectTestTarget] = []
        for index, entry in enumerate(test_targets):
            result, validated_target = validate_test_target(entry, index)
            if result or validated_target is None:
                return (1, {})
            normalized_tests.append(validated_target)
        normalized["test_targets"] = normalized_tests

    result, validated_dependencies = validate_dependencies(project.get("dependencies"))
    if result:
        return (1, {})
    if validated_dependencies is not None:
        normalized["dependencies"] = validated_dependencies

    result = apply_string_list_field(
        project, normalized, "include_dirs", "project.include_dirs"
    )
    if result:
        return (1, {})

    result = apply_string_list_field(
        project, normalized, "definitions", "project.definitions"
    )
    if result:
        return (1, {})

    result = apply_string_list_field(
        project, normalized, "compile_options", "project.compile_options"
    )
    if result:
        return (1, {})

    result = apply_string_list_field(
        project, normalized, "link_libraries", "project.link_libraries"
    )
    if result:
        return (1, {})

    result = apply_optional_string_list_field(
        project, normalized, "extra_cmake_lines", "project.extra_cmake_lines"
    )
    if result:
        return (1, {})

    if validate_renderable_values(normalized):
        return (1, {})

    return (0, normalized)
