"""Tests for field validators and project/dependency schema validation."""

from pycmkr.validation import (
    validate_and_normalize_project,
    validate_dependencies,
    validate_test_target,
)
from pycmkr.validators import (
    cmake_escape,
    validate_non_empty_string,
    validate_optional_string,
    validate_standard,
    validate_string_list,
)


def test_validate_non_empty_string_valid_string():
    code, value = validate_non_empty_string("test", "field")
    assert code == 0
    assert value == "test"


def test_validate_non_empty_string_strips_whitespace():
    code, value = validate_non_empty_string("  test  ", "field")
    assert code == 0
    assert value == "test"


def test_validate_non_empty_string_none_value():
    code, value = validate_non_empty_string(None, "field")
    assert code == 0
    assert value is None


def test_validate_non_empty_string_empty_string():
    code, value = validate_non_empty_string("", "field")
    assert code == 1
    assert value is None


def test_validate_non_empty_string_whitespace_only():
    code, value = validate_non_empty_string("  ", "field")
    assert code == 1
    assert value is None


def test_validate_non_empty_string_wrong_type_int():
    code, value = validate_non_empty_string(123, "field")
    assert code == 1
    assert value is None


def test_validate_non_empty_string_wrong_type_list():
    code, value = validate_non_empty_string(["test"], "field")
    assert code == 1
    assert value is None


def test_validate_string_list_valid():
    code, value = validate_string_list(["a", "b", "c"], "field")
    assert code == 0
    assert value == ["a", "b", "c"]


def test_validate_string_list_none_value():
    code, value = validate_string_list(None, "field")
    assert code == 0
    assert value is None


def test_validate_string_list_empty_allowed():
    code, value = validate_string_list([], "field", allow_empty=True)
    assert code == 0
    assert value == []


def test_validate_string_list_empty_not_allowed():
    code, value = validate_string_list([], "field", allow_empty=False)
    assert code == 1
    assert value is None


def test_validate_string_list_contains_empty_string():
    code, value = validate_string_list(["", "a"], "field")
    assert code == 1
    assert value is None


def test_validate_string_list_contains_whitespace_string():
    code, value = validate_string_list(["  "], "field")
    assert code == 1
    assert value is None


def test_validate_string_list_wrong_type_not_list():
    code, value = validate_string_list("not a list", "field")
    assert code == 1
    assert value is None


def test_validate_string_list_contains_int():
    code, value = validate_string_list(["a", 1], "field")
    assert code == 1
    assert value is None


def test_validate_standard_string_valid():
    code, value = validate_standard("23", "field")
    assert code == 0
    assert value == "23"


def test_validate_standard_int_valid():
    code, value = validate_standard(23, "field")
    assert code == 0
    assert value == "23"


def test_validate_standard_whitespace_string():
    code, value = validate_standard(" 23 ", "field")
    assert code == 0
    assert value == "23"


def test_validate_standard_none_not_allowed():
    code, value = validate_standard(None, "field", allow_none=False)
    assert code == 1
    assert value is None


def test_validate_standard_none_allowed():
    code, value = validate_standard(None, "field", allow_none=True)
    assert code == 0
    assert value is None


def test_validate_standard_empty_string():
    code, value = validate_standard("", "field")
    assert code == 1
    assert value is None


def test_validate_standard_wrong_type_list():
    code, value = validate_standard([], "field")
    assert code == 1
    assert value is None


def test_validate_standard_int_conversion_17():
    code, value = validate_standard(17, "field")
    assert code == 0
    assert value == "17"


def test_validate_optional_string_valid():
    code, value = validate_optional_string("foo", "field")
    assert code == 0
    assert value == "foo"


def test_validate_optional_string_none_value():
    code, value = validate_optional_string(None, "field")
    assert code == 0
    assert value is None


def test_validate_optional_string_empty_allowed():
    code, value = validate_optional_string("", "field")
    assert code == 0
    assert value == ""


def test_validate_optional_string_whitespace_allowed():
    code, value = validate_optional_string("  ", "field")
    assert code == 0
    assert value == "  "


def test_validate_optional_string_wrong_type():
    code, value = validate_optional_string(123, "field")
    assert code == 1
    assert value is None


def test_validate_test_target_valid():
    code, value = validate_test_target({"name": "test", "sources": ["test.c"]}, 0)
    assert code == 0
    assert value == {"name": "test", "sources": ["test.c"]}


def test_validate_test_target_missing_name():
    code, value = validate_test_target({"sources": ["test.c"]}, 0)
    assert code == 1
    assert value is None


def test_validate_test_target_missing_sources():
    code, value = validate_test_target({"name": "test"}, 0)
    assert code == 1
    assert value is None


def test_validate_test_target_invalid_name_type():
    code, value = validate_test_target({"name": 123, "sources": ["test.c"]}, 0)
    assert code == 1
    assert value is None


def test_validate_test_target_empty_name():
    code, value = validate_test_target({"name": "", "sources": ["test.c"]}, 0)
    assert code == 1
    assert value is None


def test_validate_test_target_empty_sources():
    code, value = validate_test_target({"name": "test", "sources": []}, 0)
    assert code == 1
    assert value is None


def test_validate_test_target_sources_contains_empty(capsys):
    code, value = validate_test_target({"name": "test", "sources": [""]}, 5)
    assert code == 1
    assert value is None
    captured = capsys.readouterr()
    assert "[5]" in captured.err


def test_validate_test_target_error_includes_index(capsys):
    code, value = validate_test_target({"name": "", "sources": ["test.c"]}, 2)
    assert code == 1
    assert value is None
    captured = capsys.readouterr()
    assert "[2]" in captured.err


def test_validate_and_normalize_project_valid_all_fields():
    project = {
        "name": "Demo",
        "main_target": "demo",
        "languages": ["CXX"],
        "main_sources": ["main.cpp"],
        "include_dirs": ["include"],
        "definitions": ["DEBUG"],
        "compile_options": ["-Wall"],
        "link_libraries": ["m"],
        "min_cmake": "3.10",
        "c_standard": "23",
        "cxx_standard": "20",
        "extra_cmake_lines": ["# extra"],
        "test_targets": [{"name": "unit", "sources": ["unit.c"]}],
    }
    code, normalized = validate_and_normalize_project(project)
    assert code == 0
    assert normalized.get("name") == "Demo"
    assert normalized.get("main_target") == "demo"
    assert normalized.get("languages") == ["CXX"]
    assert normalized.get("main_sources") == ["main.cpp"]
    assert normalized.get("include_dirs") == ["include"]
    assert normalized.get("definitions") == ["DEBUG"]
    assert normalized.get("compile_options") == ["-Wall"]
    assert normalized.get("link_libraries") == ["m"]
    assert normalized.get("min_cmake") == "3.10"
    assert normalized.get("c_standard") == "23"
    assert normalized.get("cxx_standard") == "20"
    assert normalized.get("extra_cmake_lines") == ["# extra"]
    assert normalized.get("test_targets") == [
        {"name": "unit", "sources": ["unit.c"]}
    ]


def test_validate_and_normalize_project_partial_fields():
    project = {
        "name": "Demo",
        "main_target": "demo",
        "languages": ["CXX"],
        "main_sources": ["main.cpp"],
    }
    code, normalized = validate_and_normalize_project(project)
    assert code == 0
    assert normalized.get("name") == "Demo"
    assert normalized.get("main_target") == "demo"
    assert normalized.get("languages") == ["CXX"]
    assert normalized.get("main_sources") == ["main.cpp"]
    assert "include_dirs" not in normalized or normalized.get("include_dirs") is None


def test_validate_and_normalize_project_invalid_name():
    project = {
        "name": "",
        "main_target": "demo",
        "languages": ["CXX"],
        "main_sources": ["main.cpp"],
    }
    code, normalized = validate_and_normalize_project(project)
    assert code == 1
    assert normalized == {}


def test_validate_and_normalize_project_empty_languages():
    project = {
        "name": "Demo",
        "main_target": "demo",
        "languages": [],
        "main_sources": ["main.cpp"],
    }
    code, normalized = validate_and_normalize_project(project)
    assert code == 1
    assert normalized == {}


def test_validate_and_normalize_project_invalid_test_target_entry():
    project = {
        "name": "Demo",
        "main_target": "demo",
        "languages": ["CXX"],
        "main_sources": ["main.cpp"],
        "test_targets": [{"name": "", "sources": ["unit.c"]}],
    }
    code, normalized = validate_and_normalize_project(project)
    assert code == 1
    assert normalized == {}


def test_validate_and_normalize_project_extra_cmake_lines_allow_empty():
    project = {
        "name": "Demo",
        "main_target": "demo",
        "languages": ["CXX"],
        "main_sources": ["main.cpp"],
        "extra_cmake_lines": [""],
    }
    code, normalized = validate_and_normalize_project(project)
    assert code == 0
    assert normalized.get("extra_cmake_lines") == [""]


def test_validate_dependencies_basic():
    deps = {
        "mylib": {
            "git_url": "https://github.com/user/mylib.git",
            "git_tag": "v1.0",
            "type": "static",
        }
    }
    res, validated = validate_dependencies(deps)
    assert res == 0
    assert validated == deps


def test_validate_dependencies_complex():
    deps = {
        "mylib": {
            "git_url": "https://github.com/user/mylib.git",
            "include_dirs": ["include", "src"],
            "compile_options": ["-Wall"],
            "binary_urls": {"linux": "url1"},
        }
    }
    res, validated = validate_dependencies(deps)
    assert res == 0
    assert validated is not None
    assert validated["mylib"].get("include_dirs") == ["include", "src"]
    assert validated["mylib"].get("binary_urls") == {"linux": "url1"}


def test_validate_dependencies_invalid():
    deps = {"mylib": {"include_dirs": "not a list"}}
    res, validated = validate_dependencies(deps)
    assert res == 1
    assert validated is None


def test_validate_dependencies_rejects_unknown_type():
    result, validated = validate_dependencies(
        {"fmt": {"git_url": "https://github.com/fmtlib/fmt.git", "type": "bogus"}}
    )

    assert result == 1
    assert validated is None


def test_cmake_escape_escapes_dangerous_characters():
    assert cmake_escape('test"quote') == 'test\\"quote'
    assert cmake_escape("test\\slash") == "test\\\\slash"
    assert cmake_escape("test$dollar") == "test\\$dollar"
    assert cmake_escape("test;semicolon") == "test\\;semicolon"
    assert cmake_escape("test#hash") == "test\\#hash"


def test_cmake_escape_combines_multiple_escapes():
    result = cmake_escape('test\\"$;#')
    expected = 'test\\\\\\"\\$\\;\\#'
    assert result == expected
