"""``dependencies.cmake`` manifest I/O and dependency commands."""

from pathlib import Path
from typing import Optional, Sequence

from .config import BuildConfigManager
from .console import error, info
from .constants import CPM_BOOTSTRAP_MARKER
from .dep_detect import local_dependency_found
from .files import append_line, write_text_file
from .git_url import (
    cpm_source_problem,
    dep_name_problem,
    git_url_problem,
    ref_problem,
)
from .render import (
    legacy_cpm_bootstrap_text,
    render_cpm_bootstrap,
    render_cpm_helper_signature,
)
from .types import DependencyConfig
from .validators import (
    ALLOWED_DEPENDENCY_TYPES,
    cli_token_problem,
    cmake_escape,
)


def dependency_file_path(manager: BuildConfigManager) -> Path:
    return manager.dependency_file_resolved or manager.dependency_file


def manifest_header(manager: BuildConfigManager) -> list[str]:
    """Header shared by every manifest pycmkr creates."""
    return [
        "# This file is managed by pycmkr (adddep, cpm).",
        "# Add custom dependencies with the helpers below.",
        "#",
        "# Examples:",
        f'#   {manager.dependency_local_function}("raylib")',
        f'#   {manager.dependency_fetch_function}("raylib" "https://github.com/raysan5/raylib.git")',
        f'#   {manager.dependency_cpm_function}("nlohmann_json" "https://github.com/nlohmann/json.git" GIT_TAG "v3.11.2")',
        "",
    ]


def dependency_call_line(
    dep_name: str,
    git_url: str,
    dep_config: DependencyConfig,
    cpm_fn: str,
) -> str:
    """Render one CPM helper call, shared by ``cpm`` and init-generated manifests."""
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

    return " ".join(cmd) + ")"


def ensure_dependency_file(manager: BuildConfigManager) -> int:
    path = dependency_file_path(manager)
    if path.exists():
        return 0
    return write_text_file(path, "\n".join(manifest_header(manager)) + "\n")


def cmake_call_first_arg(line: str, function: str) -> Optional[str]:
    """Return the first quoted argument of a helper call, or None.

    Literal prefix parsing; no regular expressions. Callers pass a line that is
    already stripped of leading whitespace and known not to be a comment.
    """
    head = function + "("
    if not line.startswith(head):
        return None
    rest = line[len(head):].lstrip()
    if not rest.startswith('"'):
        return None
    end = rest.find('"', 1)
    if end < 0:
        return None
    return rest[1:end]


def dependency_exists(name: str, manager: BuildConfigManager) -> bool:
    path = dependency_file_path(manager)
    if not path.exists():
        return False
    try:
        contents = path.read_text(encoding="utf-8")
    except OSError:
        return False
    functions = (
        manager.dependency_local_function,
        manager.dependency_fetch_function,
        manager.dependency_cpm_function,
    )
    candidates = {name, cmake_escape(name)}
    for line in contents.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        for function in functions:
            first_arg = cmake_call_first_arg(stripped, function)
            if first_arg in candidates:
                return True
    return False


def add_dependency(
    manager: BuildConfigManager,
    name: str,
    git_url: Optional[str],
    git_tag: Optional[str] = None,
) -> int:
    name = name.strip()
    if not name:
        error("usage: pycmkr adddep <name> [git_url] [--tag <tag_or_branch>]")
        return 2
    problem = dep_name_problem(name)
    if problem:
        error(problem)
        return 2

    if git_url:
        if "\n" in git_url or "\r" in git_url:
            error("dependency URL must not include newlines")
            return 2
        problem = git_url_problem(git_url)
        if problem:
            error(problem)
            return 2

    if git_tag:
        problem = ref_problem(git_tag)
        if problem:
            error(problem)
            return 2

    if dependency_exists(name, manager):
        info(
            f"dependency '{name}' already exists in {dependency_file_path(manager)}"
        )
        return 0

    if not git_url and not local_dependency_found(name):
        error(
            f"dependency '{name}' not found locally. "
            "Provide a git URL or check the name (e.g., 'ryalib' vs 'raylib')."
        )
        return 2

    result = ensure_dependency_file(manager)
    if result != 0:
        return result

    path = dependency_file_path(manager)
    escaped_name = cmake_escape(name)
    if git_url:
        escaped_url = cmake_escape(git_url)
        if git_tag:
            escaped_tag = cmake_escape(git_tag)
            line = (
                f'{manager.dependency_fetch_function}('
                f'"{escaped_name}" "{escaped_url}" "{escaped_tag}")'
            )
        else:
            line = (
                f'{manager.dependency_fetch_function}'
                f'("{escaped_name}" "{escaped_url}")'
            )
    else:
        line = f'{manager.dependency_local_function}("{escaped_name}")'

    result = append_line(path, line)
    if result != 0:
        return result

    info(f"added dependency '{name}' to {path}")
    return 0


def migrate_cpm_bootstrap(cpm_fn: str, project_root: Optional[Path]) -> None:
    """Upgrade the legacy eager CPM block to the lazy bootstrap, once.

    Only the exact legacy block directly after the generated helper signature
    is rewritten. Anything else is reported and left alone so that adding the
    dependency is never blocked.
    """
    if project_root is None:
        return
    path = project_root / "CMakeLists.txt"
    if not path.exists():
        return
    try:
        original = path.read_bytes()
    except OSError as exc:
        info(f"could not read {path}: {exc}")
        return
    try:
        contents = original.decode("utf-8")
    except UnicodeDecodeError:
        info(f"{path} is not UTF-8; leaving the CPM bootstrap alone")
        return
    if CPM_BOOTSTRAP_MARKER in contents:
        return
    newline = "\r\n" if "\r\n" in contents else "\n"
    legacy = legacy_cpm_bootstrap_text()
    bootstrap = render_cpm_bootstrap()
    if newline != "\n":
        legacy = legacy.replace("\n", newline)
        bootstrap = bootstrap.replace("\n", newline)
    signature = render_cpm_helper_signature(cpm_fn).rstrip("\n") + newline
    if legacy not in contents or signature not in contents:
        info(f"{path} has no known CPM bootstrap; leaving it unchanged")
        return
    migrated = contents.replace(legacy, "", 1)
    migrated = migrated.replace(signature, signature + bootstrap, 1)
    try:
        path.write_bytes(migrated.encode("utf-8"))
    except OSError as exc:
        info(f"could not update {path}: {exc}")
        return
    info(f"migrated CPM bootstrap in {path}")


def add_cpm_dependency(
    manager: BuildConfigManager,
    name: str,
    git_url: str,
    git_tag: Optional[str] = None,
    lib_type: Optional[str] = None,
    include_dirs: Optional[list[str]] = None,
    sources: Optional[list[str]] = None,
    compile_options: Optional[list[str]] = None,
    definitions: Optional[list[str]] = None,
) -> int:
    name = name.strip()
    if not name:
        error("usage: pycmkr addcpmdep <name> <git_url> [options]")
        return 2
    problem = dep_name_problem(name)
    if problem:
        error(problem)
        return 2

    if "\n" in git_url or "\r" in git_url:
        error("dependency URL must not include newlines")
        return 2
    problem = cpm_source_problem(git_url)
    if problem:
        error(problem)
        return 2

    if git_tag:
        problem = ref_problem(git_tag)
        if problem:
            error(problem)
            return 2

    if lib_type is not None and lib_type not in ALLOWED_DEPENDENCY_TYPES:
        error("--type must be one of: " + ", ".join(ALLOWED_DEPENDENCY_TYPES))
        return 2

    for option, values in (
        ("--include", include_dirs),
        ("--sources", sources),
        ("--compile-options", compile_options),
        ("--definitions", definitions),
    ):
        if values is None:
            continue
        problem = cli_token_problem(values)
        if problem:
            error(f"{option}: {problem}")
            return 2

    migrate_cpm_bootstrap(manager.dependency_cpm_function, manager.project_root)

    if dependency_exists(name, manager):
        info(
            f"dependency '{name}' already exists in {dependency_file_path(manager)}"
        )
        return 0

    result = ensure_dependency_file(manager)
    if result != 0:
        return result

    path = dependency_file_path(manager)
    dep_config: DependencyConfig = {"git_url": git_url}
    if git_tag:
        dep_config["git_tag"] = git_tag
    if lib_type:
        dep_config["type"] = lib_type
    if include_dirs:
        dep_config["include_dirs"] = include_dirs
    if sources:
        dep_config["sources"] = sources
    if compile_options:
        dep_config["compile_options"] = compile_options
    if definitions:
        dep_config["definitions"] = definitions
    line = dependency_call_line(
        name, git_url, dep_config, manager.dependency_cpm_function
    )

    result = append_line(path, line)
    if result != 0:
        return result

    info(f"added cpm dependency '{name}' to {path}")
    return 0
