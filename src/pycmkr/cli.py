"""Command-line interface: usage, argument parsing and dispatch."""

import importlib.metadata
import os
import sys
from pathlib import Path
from typing import Optional, Sequence

from .cmake_backend import (
    clean_build_dir,
    clean_if_compiler_mismatch,
    cmake_build,
    cmake_configure,
    ensure_built,
    ensure_configured,
    run_executable,
    run_tests,
)
from .config import (
    BuildConfigManager,
    apply_config_file,
    apply_env_overrides,
    discover_config_path,
    resolve_config,
    resolve_config_paths,
    resolve_project_root,
)
from .console import error, info
from .constants import DEFAULT_CONFIG_FILE_NAME
from .deps import add_cpm_dependency, add_dependency
from .init import confirm_init_root, infer_project_name, init_project
from .paths import expand_and_normalize


def usage() -> None:
    print("usage: pycmkr <command> [args...]")
    print("")
    print("commands:")
    print("  clean (cl)       remove the build directory")
    print("  configure (c)    generate build files")
    print("  build (b)        configure (if needed) and build")
    print("  run (r)          build (if needed) and run the main binary")
    print("  test (t)         build (if needed) and run configured tests")
    print("  all (a)          configure, build, and run")
    print("  init (i) [path]  create a starter CMakeLists.txt and config if missing")
    print("  adddep (d, ad)  add a dependency (local on Linux or FetchContent)")
    print("  addcpmdep (cpm)  add a CPM dependency (header-only/static auto-detection)")
    print("                   upgrades the generated CPM bootstrap in CMakeLists.txt")
    print("  help (h)         show this help text")
    print("")
    print("options:")
    print("  --cc <path>      use a specific C compiler for configuration")
    print("  --config <path>  load build defaults from a JSON file (any command)")
    print("  --tag <tag>      specify git tag or branch for adddep/addcpmdep")
    print("  --type <t>       specify library type for addcpmdep (header|static)")
    print("  --include <p>    specify include dirs for addcpmdep (semicolon-separated)")
    print("  --sources <p>    specify source patterns for addcpmdep (semicolon-separated)")
    print("  --compile-options <p>  compile options for addcpmdep (semicolon-separated)")
    print("  --definitions <p>      definitions for addcpmdep (semicolon-separated)")
    print("")
    print("examples:")
    print("  pycmkr build")
    print("  pycmkr build --cc gcc")
    print("  pycmkr run -- --config app_config.json")
    print("  pycmkr test")
    print("  pycmkr test --target unit_tests")
    print("  pycmkr init")
    print("  pycmkr init MyProject")
    print("  pycmkr init ~/new_proj")
    print("  pycmkr init ~/coding/clang/new_proj")
    print(f"  pycmkr build --config {DEFAULT_CONFIG_FILE_NAME}")
    print("  pycmkr adddep raylib")
    print("  pycmkr ad raylib https://github.com/raysan5/raylib.git")
    print("  pycmkr adddep raylib https://github.com/raysan5/raylib.git --tag 5.0")
    print("  pycmkr cpm nlohmann_json https://github.com/nlohmann/json.git --tag v3.11.2")
    print("  pycmkr cpm mylib https://github.com/user/mylib.git --type static --include include")


def parse_global_options(
    args: Sequence[str],
) -> tuple[int, Optional[str], Optional[str], list[str]]:
    """Split --cc/--config out of the argument list for every command."""
    compiler: Optional[str] = None
    config_path: Optional[str] = None
    parsed_args: list[str] = []
    index = 0
    while index < len(args):
        arg = args[index]
        if arg == "--":
            parsed_args.extend(args[index:])
            break
        if arg == "--config":
            if index + 1 >= len(args) or args[index + 1] == "--":
                error("usage: --config <path>")
                return (2, None, None, [])
            config_path = args[index + 1]
            index += 2
            continue
        if arg.startswith("--config="):
            config_path = arg.split("=", 1)[1]
            if not config_path:
                error("usage: --config <path>")
                return (2, None, None, [])
            index += 1
            continue
        if arg == "--cc":
            if index + 1 >= len(args) or args[index + 1] == "--":
                error("usage: --cc <compiler>")
                return (2, None, None, [])
            compiler = args[index + 1]
            index += 2
            continue
        if arg.startswith("--cc="):
            compiler = arg.split("=", 1)[1]
            if not compiler:
                error("usage: --cc <compiler>")
                return (2, None, None, [])
            index += 1
            continue
        parsed_args.append(arg)
        index += 1
    return (0, compiler, config_path, parsed_args)


def prepare_config(
    manager: BuildConfigManager,
    command: str,
    base_dir: Optional[Path],
    config_path: Optional[str],
) -> tuple[int, Optional[Path]]:
    """Discover, load and apply configuration for any command.

    Returns (status, config_write_path). adddep/addcpmdep work without a config
    file, but an explicitly requested config must exist.
    """
    writes_config = command == "init"
    allow_missing = command in {"init", "adddep", "addcpmdep"}
    config_env = os.environ.get("BUILD_CONFIG_FILE")
    explicit_config = config_path is not None or bool(config_env)
    known_configs = [DEFAULT_CONFIG_FILE_NAME]
    config_write_path: Optional[Path] = None
    config_candidate: Optional[Path] = None

    if writes_config and base_dir is not None and not explicit_config:
        config_candidate = base_dir / known_configs[0]
        config_write_path = config_candidate
    elif config_path is not None:
        base = base_dir if writes_config and base_dir is not None else Path.cwd()
        config_candidate, _ = expand_and_normalize(config_path, base)
    elif config_env:
        config_candidate, _ = expand_and_normalize(config_env, Path.cwd())
    else:
        config_candidate = discover_config_path(Path.cwd(), known_configs)

    if config_candidate is None:
        if writes_config and base_dir is not None:
            config_candidate = base_dir / known_configs[0]
            config_write_path = config_candidate
        elif not allow_missing:
            error("no build config found; pass --config or set BUILD_CONFIG_FILE")
            return (2, None)

    if config_candidate is not None:
        manager.config_path = config_candidate
        if config_candidate.exists():
            result = apply_config_file(config_candidate, manager)
            if result != 0:
                return (result, None)
        elif writes_config:
            config_write_path = config_candidate
        elif explicit_config:
            error(f"config file {config_candidate} not found")
            return (2, None)

    apply_env_overrides(manager)
    project_root = resolve_project_root(config_candidate)
    result = resolve_config_paths(project_root, manager)
    if result != 0:
        return (result, None)
    return (0, config_write_path)


def run_adddep(manager: BuildConfigManager, args: Sequence[str]) -> int:
    if not args or len(args) > 4:
        error("usage: pycmkr adddep <name> [git_url] [--tag <tag_or_branch>]")
        return 2
    name = args[0]
    git_url: Optional[str] = None
    git_tag: Optional[str] = None

    index = 1
    while index < len(args):
        if args[index] == "--tag":
            if index + 1 >= len(args):
                error("usage: --tag requires a value")
                return 2
            git_tag = args[index + 1]
            index += 2
        else:
            if git_url is None:
                git_url = args[index]
                index += 1
            else:
                error("usage: pycmkr adddep <name> [git_url] [--tag <tag_or_branch>]")
                return 2

    return add_dependency(manager, name, git_url, git_tag)


def run_addcpmdep(manager: BuildConfigManager, args: Sequence[str]) -> int:
    if not args:
        error("usage: pycmkr addcpmdep <name> <git_url> [options]")
        return 2
    name = args[0]
    git_url: Optional[str] = None
    git_tag: Optional[str] = None
    lib_type: Optional[str] = None
    include_dirs: Optional[list[str]] = None
    sources: Optional[list[str]] = None
    compile_options: Optional[list[str]] = None
    definitions: Optional[list[str]] = None

    index = 1
    while index < len(args):
        arg = args[index]
        if arg in {
            "--tag",
            "--type",
            "--include",
            "--sources",
            "--compile-options",
            "--definitions",
        }:
            if index + 1 >= len(args):
                error(f"usage: {arg} requires a value")
                return 2
            value = args[index + 1]
            if arg == "--tag":
                git_tag = value
            elif arg == "--type":
                lib_type = value
            elif arg == "--include":
                include_dirs = value.split(";")
            elif arg == "--sources":
                sources = value.split(";")
            elif arg == "--compile-options":
                compile_options = value.split(";")
            else:
                definitions = value.split(";")
            index += 2
        else:
            if git_url is None:
                git_url = arg
                index += 1
            else:
                error("usage: pycmkr addcpmdep <name> <git_url> [options]")
                return 2

    if not git_url:
        error("usage: pycmkr addcpmdep <name> <git_url> [options]")
        return 2

    return add_cpm_dependency(
        manager,
        name,
        git_url,
        git_tag,
        lib_type,
        include_dirs,
        sources,
        compile_options,
        definitions,
    )


def main() -> int:
    if len(sys.argv) < 2:
        usage()
        return 2

    command = sys.argv[1]
    if command in {"-v", "--version"}:
        try:
            version = importlib.metadata.version("pycmkr")
        except importlib.metadata.PackageNotFoundError:
            version = "0.1.0"
        print(f"pycmkr {version}")
        return 0
    args = sys.argv[2:]

    aliases = {
        "cl": "clean",
        "c": "configure",
        "b": "build",
        "r": "run",
        "t": "test",
        "a": "all",
        "i": "init",
        "d": "adddep",
        "ad": "adddep",
        "cpm": "addcpmdep",
        "h": "help",
    }
    command = aliases.get(command, command)
    if command in {"help", "-h", "--help"}:
        usage()
        return 0
    status, compiler, config_path, args = parse_global_options(args)
    if status != 0:
        return status
    if args and args[0] == "--":
        args = args[1:]

    manager = BuildConfigManager()
    base_dir = None
    project_name: Optional[str] = None
    if command == "init":
        if len(args) > 1:
            error("usage: pycmkr init [path]")
            return 2
        if args:
            path_arg = args[0].strip()
            if not path_arg:
                error("usage: pycmkr init [path]")
                return 2
            base_dir = Path(path_arg).expanduser()
            project_name = infer_project_name(base_dir.resolve())
        else:
            base_dir = Path.cwd()
            if not confirm_init_root(base_dir):
                info("init canceled")
                return 1
            project_name = infer_project_name(base_dir)

    status, config_write_path = prepare_config(manager, command, base_dir, config_path)
    if status != 0:
        return status
    resolved_config = resolve_config(manager)

    if command == "adddep":
        return run_adddep(manager, args)
    if command == "addcpmdep":
        return run_addcpmdep(manager, args)

    if command == "init":
        if base_dir is None:
            error("missing base directory for init")
            return 2
        if project_name is None:
            error("missing project name for init")
            return 2
        if not base_dir.exists():
            try:
                base_dir.mkdir(parents=True, exist_ok=True)
            except OSError as exc:
                error(f"failed to create {base_dir}: {exc}")
                return 1
        return init_project(
            manager, resolved_config, config_write_path, base_dir, project_name
        )

    if command == "configure":
        clean_if_compiler_mismatch(resolved_config, compiler)
        return cmake_configure(resolved_config, compiler)
    if command == "clean":
        return clean_build_dir(resolved_config)
    if command == "build":
        return ensure_built(resolved_config, compiler)
    if command == "run":
        result = ensure_built(resolved_config, compiler)
        if result != 0:
            return result
        return run_executable(resolved_config, args)
    if command == "test":
        result = ensure_configured(resolved_config, compiler)
        if result != 0:
            return result
        target = resolved_config["default_test_target"]
        targets = resolved_config["test_targets"]
        if args:
            if len(args) == 2 and args[0] in {"--target", "-t"}:
                target = args[1]
                targets = [target]
            else:
                error("usage: pycmkr test [--target name]")
                return 2
        if not targets:
            if target:
                targets = [target]
            else:
                error("no test targets configured")
                return 2
        return run_tests(resolved_config, targets)
    if command == "all":
        result = cmake_configure(resolved_config, compiler)
        if result != 0:
            return result
        result = cmake_build(resolved_config)
        if result != 0:
            return result
        return run_executable(resolved_config, args)

    error(f"unknown command '{command}'")
    usage()
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
