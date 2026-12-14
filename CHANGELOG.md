# Changelog

All notable changes to this project are documented in this file. The format is
based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the
project follows [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

Nothing has been published yet; everything below is the 0.1.0 development line.

## [Unreleased]

### Added

- `init` now creates `dependencies.cmake` when it scaffolds a project: the
  manifest header plus one call per `project.dependencies` entry, or just the
  header when there are none.
- The CPM bootstrap is downloaded lazily and pinned: CPM 0.43.2 with a SHA-256
  check, fetched only when a `project_add_cpm_dependency` call runs during
  configure and cached in `$XDG_CACHE_HOME/CPM` or `~/.cache/CPM`.
- Offline escape hatches: vendor `cmake/CPM.cmake`, pass
  `-DCPM_SOURCE_LOCATION=<path>`, or point `-DCPM_URL` / `-DCPM_SHA256` at a
  mirror.
- `pyright` ships in the `dev` extra next to `pytest>=8`.
- This changelog.

### Changed

- `dependencies.cmake` is now the single source of dependencies. A generated
  `CMakeLists.txt` defines the helpers and ends with
  `include("<dependency_file>" OPTIONAL)`; dependency calls are no longer
  rendered into it. `project.dependencies` is read by `init` only, and editing
  it after `init` has no effect.
- CPM dependencies are fetched with `DOWNLOAD_ONLY YES` before pycmkr builds
  the library target, so a dependency's own build is not duplicated.
- `pycmkr --version` reports the installed distribution metadata; the
  duplicated version literal is gone.
- `build`/`run`/`test` re-run CMake when `build_dir/CMakeCache.txt` is missing,
  and a missing Ninja is an error on Linux/macOS instead of a silent fallback
  to another generator.
- `init` prints a note when the config file's root differs from the directory
  it scaffolds, because build commands run from the config root.
- Requires Python 3.14.

### Removed

- The global build-config singleton and its getter/setter boilerplate;
  `BuildConfigManager` is passed explicitly.
- Regex-based argument and CMake-text parsing, replaced with literal string
  handling and dedicated parsers.
- `assert`-based type narrowing and `# type: ignore` escapes.

### Fixed

- Invalid dependency input is rejected before anything is written: non-string
  list entries, unsafe names/URLs/tags, `--type` values other than
  `header`/`static`, and CMake metacharacters in rendered values.
- `adddep` and `addcpmdep`/`cpm` honour `dependency_file` and `--config`
  instead of writing `./dependencies.cmake`.
- `cpm` recognises existing CPM calls when de-duplicating, so the same
  dependency is not appended twice.
- Appending to the manifest keeps entries on separate lines when the file does
  not end with a newline.
- A failed or mismatched CPM download removes the temporary file and reports an
  actionable error instead of leaving a partial `CPM.cmake`.
- Missing `cmake`/`ninja`/test executables are reported as errors rather than
  tracebacks; build-dir removal and file writes report the failing path.
- An empty `project` object is accepted, and malformed config values produce a
  config error instead of a crash.
- Integration tests skip automatically, naming the missing tool, when CMake or
  Ninja is absent.

### Upgrading

Projects scaffolded before this line of work keep their dependency calls inside
`CMakeLists.txt`. `init` deliberately does not migrate or rewrite them: it only
creates the manifest on the run that creates `CMakeLists.txt`. Run `pycmkr cpm`
once to upgrade a legacy CPM bootstrap in place, and move any remaining calls
into `dependencies.cmake` (or leave them; the generated helpers still work).
