"""Template loading and rendering of generated CMake and source files."""

from importlib import resources
from pathlib import Path
from typing import Mapping

from .constants import (
    CMAKE_CXX_STANDARD_VAR,
    CMAKE_C_STANDARD_VAR,
    CPM_SHA256,
    CPM_URL,
    DEFAULT_PROJECT_NAME,
)
from .paths import cmake_path
from .types import ProjectConfig
from .validators import cmake_escape

TEMPLATE_PACKAGE = "pycmkr"
TEMPLATE_DIRECTORY = "templates"
CMAKELISTS_TEMPLATE = "CMakeLists.txt.in"
CPM_BOOTSTRAP_TEMPLATE = "cpm_bootstrap.cmake.in"
LEGACY_CPM_BOOTSTRAP_TEMPLATE = "legacy_cpm_bootstrap.cmake"
CPM_HELPER_SIGNATURE_TEMPLATE = "cpm_helper_signature.in"

CPM_URL_TOKEN = "@CPM_URL@"
CPM_SHA256_TOKEN = "@CPM_SHA256@"


def read_template(name: str) -> str:
    resource = resources.files(TEMPLATE_PACKAGE).joinpath(TEMPLATE_DIRECTORY, name)
    return resource.read_text(encoding="utf-8")


def render_template(
    text: str,
    inline: Mapping[str, str],
    blocks: Mapping[str, list[str]],
) -> str:
    """Substitute tokens line by line.

    A line made up only of a block token is replaced by that block's lines (or
    dropped when the block is empty). Inline tokens are replaced in place.
    """
    output: list[str] = []
    for line in text.split("\n"):
        block = blocks.get(line.strip())
        if block is not None:
            output.extend(block)
            continue
        for token, value in inline.items():
            line = line.replace(token, value)
        output.append(line)
    return "\n".join(output).rstrip() + "\n"


def render_cpm_bootstrap() -> str:
    """Render the lazy CPM bootstrap emitted inside the CPM helper."""
    return render_template(
        read_template(CPM_BOOTSTRAP_TEMPLATE),
        {CPM_URL_TOKEN: CPM_URL, CPM_SHA256_TOKEN: CPM_SHA256},
        {},
    )


def legacy_cpm_bootstrap_text() -> str:
    """Exact pre-lazy bootstrap block, used only to recognise legacy projects."""
    return read_template(LEGACY_CPM_BOOTSTRAP_TEMPLATE)


def render_cpm_helper_signature(cpm_fn: str) -> str:
    """Signature line that anchors the legacy bootstrap migration."""
    return render_template(
        read_template(CPM_HELPER_SIGNATURE_TEMPLATE),
        {"@CPM_FN@": cpm_fn},
        {},
    )


def _cmake_list_lines(name: str, entries: list[str]) -> list[str]:
    lines = [f"set({name}"]
    for entry in entries:
        lines.append(f"  {entry}")
    lines.append(")")
    lines.append("")
    return lines


def _language_standard_lines(project: ProjectConfig) -> list[str]:
    languages = project["languages"]
    lines: list[str] = []
    if "C" in languages and project.get("c_standard"):
        lines.append(f"set({CMAKE_C_STANDARD_VAR} {project['c_standard']})")
    if "CXX" in languages and project.get("cxx_standard"):
        lines.append(f"set({CMAKE_CXX_STANDARD_VAR} {project['cxx_standard']})")
    if "C" in languages or "CXX" in languages:
        lines.append("")
    return lines


def _executable_lines(project: ProjectConfig) -> list[str]:
    targets: list[tuple[str, list[str]]] = [
        (project["main_target"], project["main_sources"])
    ]
    targets.extend(
        (target["name"], target["sources"]) for target in project["test_targets"]
    )
    lines: list[str] = []
    for name, sources in targets:
        lines.append(f"add_executable({name}")
        for source in sources:
            lines.append(f"  {source}")
        lines.append(")")
        lines.append("")
    return lines


def _dependency_call_lines(project: ProjectConfig, cpm_fn: str) -> list[str]:
    dependencies = project.get("dependencies", {})
    if not dependencies:
        return []
    lines = ["# Dependencies from config"]
    for dep_name, dep_config in dependencies.items():
        git_url = dep_config.get("git_url")
        if not git_url:
            continue

        cmd = [f'{cpm_fn}("{cmake_escape(dep_name)}" "{cmake_escape(git_url)}"']

        git_tag = dep_config.get("git_tag")
        if git_tag is not None:
            cmd.append(f'GIT_TAG "{cmake_escape(git_tag)}"')

        lib_type = dep_config.get("type")
        if lib_type is not None:
            cmd.append(f'TYPE "{cmake_escape(lib_type)}"')

        include_dirs = dep_config.get("include_dirs")
        if include_dirs is not None:
            dirs = ";".join(cmake_escape(entry) for entry in include_dirs)
            cmd.append(f'INCLUDE_DIRS "{dirs}"')

        sources = dep_config.get("sources")
        if sources is not None:
            srcs = ";".join(cmake_escape(entry) for entry in sources)
            cmd.append(f'SOURCES "{srcs}"')

        compile_options = dep_config.get("compile_options")
        if compile_options is not None:
            opts = ";".join(cmake_escape(entry) for entry in compile_options)
            cmd.append(f'COMPILE_OPTIONS "{opts}"')

        definitions = dep_config.get("definitions")
        if definitions is not None:
            defs = ";".join(cmake_escape(entry) for entry in definitions)
            cmd.append(f'DEFINITIONS "{defs}"')

        lines.append(" ".join(cmd) + ")")
    lines.append("")
    return lines


def _project_option_lines(project: ProjectConfig) -> list[str]:
    include_dirs = project.get("include_dirs") or []
    definitions = project.get("definitions") or []
    compile_options = project.get("compile_options") or []
    link_libraries = project.get("link_libraries") or []

    lines: list[str] = []
    if include_dirs:
        lines.extend(_cmake_list_lines("PROJECT_INCLUDE_DIRS", include_dirs))
    if definitions:
        lines.extend(_cmake_list_lines("PROJECT_DEFINITIONS", definitions))
    if compile_options:
        lines.extend(_cmake_list_lines("PROJECT_COMPILE_OPTIONS", compile_options))
    if link_libraries:
        lines.extend(_cmake_list_lines("PROJECT_LINK_LIBRARIES", link_libraries))

    if include_dirs or definitions or compile_options or link_libraries:
        lines.extend(
            [
                "foreach(target_name IN LISTS PROJECT_TARGETS)",
                "  if(TARGET ${target_name})",
            ]
        )
        if include_dirs:
            lines.append(
                "    target_include_directories(${target_name} PRIVATE ${PROJECT_INCLUDE_DIRS})"
            )
        if definitions:
            lines.append(
                "    target_compile_definitions(${target_name} PRIVATE ${PROJECT_DEFINITIONS})"
            )
        if compile_options:
            lines.append(
                "    target_compile_options(${target_name} PRIVATE ${PROJECT_COMPILE_OPTIONS})"
            )
        if link_libraries:
            lines.append(
                "    target_link_libraries(${target_name} PRIVATE ${PROJECT_LINK_LIBRARIES})"
            )
        lines.extend(
            [
                "  endif()",
                "endforeach()",
                "",
            ]
        )
    return lines


def render_cmakelists(
    project: ProjectConfig,
    dependency_file: Path,
    dependency_file_abs: bool,
    local_fn: str,
    fetch_fn: str,
    cpm_fn: str,
) -> str:
    """Render the generated ``CMakeLists.txt`` from the package template."""
    include_path = cmake_path(dependency_file)
    if not dependency_file_abs:
        include_path = "${CMAKE_SOURCE_DIR}/" + include_path

    target_names = [project["main_target"]]
    target_names.extend(target["name"] for target in project["test_targets"])

    inline = {
        "@MIN_CMAKE@": project["min_cmake"],
        "@PROJECT_NAME@": project["name"],
        "@LANGUAGES@": " ".join(project["languages"]),
        "@LOCAL_FN@": local_fn,
        "@FETCH_FN@": fetch_fn,
        "@CPM_FN@": cpm_fn,
        "@DEPENDENCY_INCLUDE@": include_path,
    }
    blocks = {
        "@LANGUAGE_STANDARDS@": _language_standard_lines(project),
        "@EXECUTABLES@": _executable_lines(project),
        "@TARGET_NAMES@": [f"  {name}" for name in target_names],
        "@CPM_BOOTSTRAP@": render_cpm_bootstrap().splitlines(),
        "@DEPENDENCY_CALLS@": _dependency_call_lines(project, cpm_fn),
        "@PROJECT_OPTION_BLOCKS@": _project_option_lines(project),
        "@EXTRA_LINES@": list(project.get("extra_cmake_lines") or []),
    }
    return render_template(read_template(CMAKELISTS_TEMPLATE), inline, blocks)


def render_main_source(project: ProjectConfig, path: Path) -> str:
    name = project.get("name", DEFAULT_PROJECT_NAME).replace('"', '\\"')
    suffix = path.suffix.lower()
    if suffix in {".cpp", ".cc", ".cxx", ".c++"}:
        return (
            "#include <iostream>\n\n"
            "int main() {\n"
            f'  std::cout << "Hello from {name}." << std::endl;\n'
            "  return 0;\n"
            "}\n"
        )
    return (
        "#include <stdio.h>\n\n"
        "int main(void) {\n"
        f'  puts("Hello from {name}.");\n'
        "  return 0;\n"
        "}\n"
    )
