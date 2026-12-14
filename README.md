# pycmkr: a CMake/Ninja wrapper for C and C++ projects

`pycmkr` puts the everyday CMake loop behind short commands: `configure`,
`build`, `run`, `test`, `clean`, plus `init` for scaffolding and `adddep` /
`addcpmdep` for dependencies. Every command reads the same JSON config, so a
project's defaults live in one file instead of in a shell history.

Both C and C++ are supported: `project.languages` picks the languages CMake is
asked for, and `project.c_standard` / `project.cxx_standard` set the language
standards. `init` writes a C or C++ starter source depending on the file
extension of the first `main_sources` entry.

## Requirements

- Python 3.14 or newer
- CMake 3.20 or newer (a project can raise the floor with `project.min_cmake`)
- Ninja on Linux and macOS; on Windows Ninja is used when present and CMake's
  default generator is used otherwise

The package has no third-party runtime dependencies; everything it needs is in
the standard library.

## Installation

### Using pipx (Recommended)

pipx installs the tool in an isolated environment while making it globally available:

```bash
# Install pipx (on Arch Linux)
sudo pacman -S python-pipx

# Install the build tool in editable mode for development
pipx install -e .

# Or install normally
pipx install .
```

### Using pip (Alternative)

Install to your user directory:

```bash
# Install to ~/.local/bin
pip install --user -e .

# Make sure ~/.local/bin is in your PATH
export PATH="$HOME/.local/bin:$PATH"
```

### Note for Arch Linux Users

On Arch and many modern Linux distributions, global pip installs are discouraged
to avoid conflicts with system packages. Use pipx or the `--user` flag as shown above.

## Quick Start

After installation, the `pycmkr` command is available:

```bash
pycmkr init
pycmkr build
pycmkr run
```

`test` needs test targets in `build_config.json`; see
`project.test_targets` below. `pycmkr init` without a path asks for
confirmation before scaffolding the current directory. To scaffold somewhere
else, pass the directory:

```bash
pycmkr init ~/projects/demo
```

If the tool is not installed, the compatibility entry point works the same way:

```bash
python main.py init
python main.py build
python main.py run
```

## Commands

| Command | Aliases | What it does |
|---|---|---|
| `clean` | `cl` | Removes `build_dir`, refusing paths outside the project root or unsafe targets. |
| `configure` | `c` | Runs CMake configure into `build_dir` (Ninja; `--cc` selects the C compiler). |
| `build` | `b` | Configures when needed, then builds the default target. |
| `run` | `r` | Builds, then runs the main executable. Arguments after `--` are forwarded to it. |
| `test` | `t` | Configures when needed, then builds and runs each configured test target. |
| `all` | `a` | Configure, build, and run in one go. |
| `init` | `i` | Creates the starter `CMakeLists.txt`, `build_config.json`, manifest, and main source that are missing. Takes an optional `path`. |
| `adddep` | `d`, `ad` | Appends a local or FetchContent dependency to `dependencies.cmake`. |
| `addcpmdep` | `cpm` | Appends a CPM dependency to `dependencies.cmake`. |
| `help` | `h` | Prints the usage text. |
| `--version`, `-v` | | Prints the version reported by the installed package metadata. |

`test` runs the built test binaries directly; it does not go through CTest.

## Options

Global, accepted by every command:

- `--cc <path>`: use a specific C compiler for configuration. If the build
  directory was configured with a different compiler, it is cleaned first.
- `--config <path>`: load build defaults from a JSON file. For `init` this is
  also the file that gets written when it does not exist.

`adddep`:

- `--tag <tag_or_branch>`: pin the FetchContent checkout. It only applies when
  a git URL is given; a local lookup has no ref to pin.

`addcpmdep`:

- `--tag <tag_or_branch>`: CPM `GIT_TAG`; defaults to `HEAD`.
- `--type <header|static>`: library type. Without it the type is detected from
  the fetched sources (a library with sources is treated as `static`).
- `--include <path[;path]>`: include directories for the dependency.
- `--sources <glob[;glob]>`: source globs for a `static` dependency.
- `--compile-options <opt[;opt]>`: compile options applied to the dependency target.
- `--definitions <name[;name]>`: compile definitions applied to the dependency target.

`test`:

- `--target <name>` (or `-t <name>`): run a single target instead of all
  configured test targets.

## Usage Examples

```bash
# Initialize a new project in the current directory
pycmkr init

# Initialize a new project in a specific directory
pycmkr init ~/projects/my_new_project

# Configure, build, run, and test the current project
pycmkr configure
pycmkr build
pycmkr run -- --config app_config.json
pycmkr test --target unit_tests

# Build with a specific compiler
pycmkr build --cc gcc

# Use a custom config file
pycmkr build --config custom_build.json

# Add a dependency found on the system (pkg-config or include/library paths)
pycmkr adddep raylib

# Add a dependency via FetchContent (git URL)
pycmkr adddep raylib https://github.com/raysan5/raylib.git

# Add a pinned FetchContent dependency
pycmkr adddep raylib https://github.com/raysan5/raylib.git --tag 5.5

# Add a CPM dependency
pycmkr cpm nlohmann_json https://github.com/nlohmann/json.git --tag v3.11.2

# Add a CPM static library with explicit include dirs and sources
pycmkr cpm mylib https://github.com/user/mylib.git \
  --type static --include include --sources "src/*.c;src/*.cpp"
```

## Generated Project Files

`init` only creates files that do not exist, and reports
`nothing to initialize; files already exist` when there is nothing to do.

| File | Contents |
|---|---|
| `CMakeLists.txt` | Generated from the project config: language standards, main and test executables, project-wide include directories, definitions, compile options, link libraries, the dependency helpers, an `include("<dependency_file>" OPTIONAL)` line, and any `extra_cmake_lines`. |
| `build_config.json` | The defaults `pycmkr` reads back, including the project section. |
| `dependencies.cmake` | The dependency manifest (see below). Created when `init` also creates `CMakeLists.txt`, and by the first `adddep` / `addcpmdep`. |
| first `main_sources` file | A C starter (`main.c`) or, for a `.cpp`/`.cc`/`.cxx`/`.c++` name, a C++ starter. |

If `--config <path>` points at a directory other than the target directory, the
config file's directory is the project root for build commands; `init` still
writes `CMakeLists.txt` and the main source into the target directory and
prints a note saying so.

## JSON Config

Example file:

```json
{
  "build_dir": "build",
  "default_test_target": "unit_tests",
  "test_targets": [
    "unit_tests"
  ],
  "dependency_file": "dependencies.cmake",
  "dependency_local_function": "project_add_local_dependency",
  "dependency_fetch_function": "project_add_fetch_dependency",
  "dependency_cpm_function": "project_add_cpm_dependency",
  "project": {
    "name": "MyProject",
    "languages": [
      "C"
    ],
    "min_cmake": "3.20",
    "c_standard": "23",
    "cxx_standard": null,
    "main_target": "main",
    "main_sources": [
      "main.c"
    ],
    "test_targets": [
      {
        "name": "unit_tests",
        "sources": [
          "unit_tests.c"
        ]
      }
    ],
    "dependencies": {
      "nlohmann_json": {
        "git_url": "https://github.com/nlohmann/json.git",
        "git_tag": "v3.11.2",
        "type": "header"
      }
    },
    "include_dirs": [
      "includes"
    ],
    "definitions": [],
    "compile_options": [],
    "link_libraries": [],
    "extra_cmake_lines": []
  }
}
```

All fields are optional. If omitted, built-in defaults are used.

Top-level fields:

- `build_dir`: where CMake configures and builds (default `build`)
- `default_test_target`: target `pycmkr test` runs when `test_targets` is empty
- `test_targets`: the CMake targets `pycmkr test` builds and runs
- `dependency_file`: the manifest path (default `dependencies.cmake`)
- `dependency_local_function`, `dependency_fetch_function`,
  `dependency_cpm_function`: the helper names generated into `CMakeLists.txt`
  and used when writing manifest entries

### Discovery and the Project Root

`--config <path>` or `BUILD_CONFIG_FILE` selects a config explicitly. Otherwise
`pycmkr` searches upward from the current directory and uses the first
`build_config.json` it finds, so commands work from a subdirectory of the
project. `build` and the other build commands need a config; `init`, `adddep`,
and `addcpmdep` work without one.

The directory containing the active config file is the project root. Relative
paths like `build_dir` and `dependency_file` resolve against that root, and
CMake is pointed at the root. The `dependency_file` path must resolve within the
project root; absolute paths are allowed only if they stay inside the root after
normalization.

### Project Fields Used by `init`

- `project.name`: CMake project name. `init` also derives a name from the target
  directory and sanitizes both to letters, digits, and `_`.
- `project.languages`: CMake languages (e.g., `["C"]`, `["C", "CXX"]`). Include
  `CXX` when any source is C++.
- `project.min_cmake`: minimum CMake version
- `project.c_standard`: C standard to set (or `null` to omit)
- `project.cxx_standard`: C++ standard to set (or `null` to omit)
- `project.main_target`: main executable target name
- `project.main_sources`: sources for the main target
- `project.test_targets`: list of `{ "name": "...", "sources": [...] }`
- `project.dependencies`: init-time dependency input; see below
- `project.include_dirs`: include directories applied to all targets
- `project.definitions`: compile definitions applied to all targets
- `project.compile_options`: compile options applied to all targets
- `project.link_libraries`: link libraries applied to all targets
- `project.extra_cmake_lines`: raw CMake lines appended to the template

### Dependencies

Dependency helper calls live in `dependencies.cmake`, not in `CMakeLists.txt`.
The generated `CMakeLists.txt` defines the helpers and ends with
`include("<dependency_file>" OPTIONAL)`, so the manifest is the one place where
dependencies are declared, and editing it is enough.

`project.dependencies` is an **init-time** input: the run that creates
`CMakeLists.txt` translates each entry into a call in the manifest. After that
the manifest is authoritative:

- use `pycmkr adddep` / `pycmkr cpm`, which append to it, or
- edit `dependencies.cmake` directly.

Changing `project.dependencies` after `init` has no effect. If a project already
has a `CMakeLists.txt`, `init` leaves the manifest alone, so re-running `init`
cannot duplicate entries.

Entries without a `git_url` are skipped by `init`; use
`project_add_local_dependency("name")` in the manifest for those. The manifest
accepts three helpers:

```cmake
project_add_local_dependency("raylib")
project_add_fetch_dependency("raylib" "https://github.com/raysan5/raylib.git")
project_add_cpm_dependency(
  "nlohmann_json" "https://github.com/nlohmann/json.git"
  GIT_TAG "v3.11.2" TYPE "header")
```

- `project_add_local_dependency` looks the name up with `pkg-config` and then
  through `LIBRARY_PATH` / `LD_LIBRARY_PATH` and `CPATH` / `C_INCLUDE_PATH` /
  `CPLUS_INCLUDE_PATH` (falling back to the usual system prefixes) and links
  what it finds. Local lookup is Linux/macOS only: the generated helper stops
  with a clear error on Windows, where a git URL is the supported route.
- `project_add_fetch_dependency` uses `FetchContent` and links the dependency
  target named `<name>` or `<name>::<name>`.
- `project_add_cpm_dependency` fetches with CPM, then builds either an
  `INTERFACE` (header-only) or `STATIC` library target that the project links.
  The type and include directories are detected unless `TYPE` /
  `INCLUDE_DIRS` are given; `examples`, `tests`, `benchmarks`, `docs`, and
  `samples` are ignored during detection. `SOURCES`, `COMPILE_OPTIONS`, and
  `DEFINITIONS` are available when detection is not enough.

`pycmkr adddep <name> [git_url]` appends a local or FetchContent call. Without a
URL it checks that the dependency exists on this machine first.
`pycmkr addcpmdep <name> <source>` appends a CPM call; the source is a git URL
(HTTPS or `git@`) or a local path starting with `./`, `../`, or `/`.

Both commands validate before writing: names are limited to letters, digits,
`_`, `.`, and `-`; URLs must be HTTPS or `git@` (no query strings, fragments, or
shell metacharacters); tags cannot contain newlines, `;`, `#`, or `"`. A name
that already exists in the manifest is reported and left alone. `addcpmdep`
also upgrades the old eager CPM bootstrap in a generated `CMakeLists.txt` to
the current lazy one, once.

Dependency entries also accept `binary_urls`, `binary_url`, `include_url`, and
`include_subdir`. They are reserved for prebuilt-binary support, are validated,
and have no effect today.

### CPM Bootstrap, Caching, and Offline Builds

CPM is only needed when a `project_add_cpm_dependency` call actually runs during
CMake configure; a project without CPM dependencies never downloads anything.
The bootstrap is pinned to CPM 0.43.2 and verified by SHA-256.

The downloaded `CPM.cmake` lives in `$XDG_CACHE_HOME/CPM/CPM.cmake` or
`~/.cache/CPM/CPM.cmake` (`%USERPROFILE%\.cache\CPM` on Windows, and
`<build_dir>/_cpm_cache` when no home directory is known). A cached copy is
re-hashed on every configure; a mismatch is removed and fetched again. If the
build already provides `CPMAddPackage` (for example from an enclosing project),
the bootstrap is skipped entirely.

For an offline or firewalled machine there are three escape hatches:

- vendor the file at `cmake/CPM.cmake` inside the project root (checked first),
- configure with `-DCPM_SOURCE_LOCATION=/path/to/CPM.cmake`, or
- point `-DCPM_URL` / `-DCPM_SHA256` at a mirror and its hash.

## Environment Overrides

Environment variables are applied after the config file:

- `BUILD_CONFIG_FILE`: load a JSON config without passing `--config`
- `BUILD_DIR`: override `build_dir`
- `MAIN_TARGET`: override `project.main_target`
- `TEST_TARGET`: override `default_test_target`
- `TEST_TARGETS`: override `test_targets` (comma-separated)
- `DEPENDENCY_FILE`: override `dependency_file`
- `DEPENDENCY_LOCAL_FUNCTION`: override `dependency_local_function`
- `DEPENDENCY_FETCH_FUNCTION`: override `dependency_fetch_function`
- `DEPENDENCY_CPM_FUNCTION`: override `dependency_cpm_function`

## Exit Codes

- `0`: success, including "already present" and "nothing to do" results
- `1`: an operation failed (init canceled, unsafe `clean`, unreadable or
  invalid config file, config write or file I/O error, a value rejected while
  rendering)
- `2`: usage error (unknown command, bad or missing flag value, invalid
  dependency name/URL/type, no config found for a build command)

When an external command fails, its exit code is returned as-is; a command that
is not installed returns `127` with a message naming it.

## Testing

Install the development extras and run pytest:

```bash
pip install -e ".[dev]"
pytest
```

Unit tests are the default. Integration tests copy `tests/fixtures/minimal_project`
and need CMake and Ninja; they are skipped automatically, naming the missing
tool, when either is absent:

```bash
pytest -m integration
```

`pytest --type unit`, `--type integration`, or `--type all` selects the same
groups explicitly. Static checking uses the same dev extra:

```bash
pyright
```

## Uninstalling

```bash
# If installed with pipx
pipx uninstall pycmkr

# If installed with pip
pip uninstall pycmkr
```
