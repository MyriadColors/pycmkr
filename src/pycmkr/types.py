"""Typed configuration shapes shared by the package."""

from pathlib import Path
from typing import Optional, TypedDict, TypeAlias, TypeVar

T = TypeVar("T")


class ProjectTestTarget(TypedDict):
    name: str
    sources: list[str]


class DependencyConfig(TypedDict, total=False):
    git_url: str
    git_tag: str
    type: str
    include_dirs: list[str]
    sources: list[str]
    compile_options: list[str]
    definitions: list[str]
    # Reserved for future binary-download support; validation accepts them but
    # rendering ignores them today.
    binary_urls: dict[str, str]
    binary_url: str
    include_url: str
    include_subdir: str


# `dependencies` is an init-time input: init translates each entry into a call
# in dependencies.cmake. The manifest is authoritative after init; use
# `pycmkr adddep` / `pycmkr cpm` or edit the manifest directly.
class ProjectConfig(TypedDict):
    name: str
    languages: list[str]
    min_cmake: str
    c_standard: Optional[str]
    cxx_standard: Optional[str]
    main_target: str
    main_sources: list[str]
    test_targets: list[ProjectTestTarget]
    dependencies: dict[str, DependencyConfig]
    include_dirs: list[str]
    definitions: list[str]
    compile_options: list[str]
    link_libraries: list[str]
    extra_cmake_lines: list[str]


class ProjectConfigOverrides(TypedDict, total=False):
    name: str
    languages: list[str]
    min_cmake: str
    c_standard: Optional[str]
    cxx_standard: Optional[str]
    main_target: str
    main_sources: list[str]
    test_targets: list[ProjectTestTarget]
    dependencies: dict[str, DependencyConfig]
    include_dirs: list[str]
    definitions: list[str]
    compile_options: list[str]
    link_libraries: list[str]
    extra_cmake_lines: list[str]


class BuildConfig(TypedDict):
    build_dir: Path
    default_test_target: Optional[str]
    test_targets: list[str]
    dependency_file: Path
    dependency_local_function: str
    dependency_fetch_function: str
    dependency_cpm_function: str
    project: Optional[ProjectConfigOverrides]
    project_root: Optional[Path]
    build_dir_resolved: Optional[Path]
    dependency_file_resolved: Optional[Path]
    dependency_file_cmake: Optional[Path]
    dependency_file_cmake_abs: bool
    config_path: Optional[Path]


class WriteConfig(TypedDict):
    build_dir: Path
    default_test_target: Optional[str]
    test_targets: list[str]
    dependency_file: Path
    dependency_local_function: str
    dependency_fetch_function: str
    dependency_cpm_function: str
    project: ProjectConfig


class ResolvedBuildConfig(TypedDict):
    project_root: Path
    build_dir: Path
    default_test_target: Optional[str]
    test_targets: list[str]
    dependency_file: Path
    dependency_file_cmake: Path
    dependency_file_cmake_abs: bool
    dependency_local_function: str
    dependency_fetch_function: str
    dependency_cpm_function: str
    project: ProjectConfig


ValidationResult: TypeAlias = tuple[int, Optional[T]]
StringValidationResult: TypeAlias = tuple[int, Optional[str]]
ListValidationResult: TypeAlias = tuple[int, Optional[list[str]]]
ProjectValidationResult: TypeAlias = tuple[int, ProjectConfigOverrides]
TestTargetValidationResult: TypeAlias = tuple[int, Optional[ProjectTestTarget]]
PathLike: TypeAlias = Path | str
OptionalPathLike: TypeAlias = PathLike | None
