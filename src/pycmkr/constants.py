"""Static defaults and pinned third-party coordinates."""

from pathlib import Path

DEFAULT_BUILD_DIR = Path("build")
DEFAULT_DEPENDENCY_FILE = Path("dependencies.cmake")
DEFAULT_DEPENDENCY_LOCAL_FUNCTION = "project_add_local_dependency"
DEFAULT_DEPENDENCY_FETCH_FUNCTION = "project_add_fetch_dependency"
DEFAULT_DEPENDENCY_CPM_FUNCTION = "project_add_cpm_dependency"
DEFAULT_PROJECT_NAME = "Project"
DEFAULT_PROJECT_LANGUAGES = ["C"]
DEFAULT_MIN_CMAKE = "3.20"
DEFAULT_C_STANDARD = "23"
DEFAULT_MAIN_TARGET = "main"
DEFAULT_MAIN_SOURCE = "main.c"
DEFAULT_CONFIG_FILE_NAME = "build_config.json"
DEFAULT_CMAKE_GENERATOR = "Ninja"
CMAKE_C_STANDARD_VAR = "CMAKE_C_STANDARD"
CMAKE_CXX_STANDARD_VAR = "CMAKE_CXX_STANDARD"
CMAKE_CACHE_FILE_NAME = "CMakeCache.txt"
CMAKE_C_COMPILER_PREFIX = "CMAKE_C_COMPILER:"
DEFAULT_EXECUTABLE_SUFFIX = ".exe"
WINDOWS_BUILD_CONFIG_DIRS = ("Debug", "Release", "RelWithDebInfo", "MinSizeRel")

CPM_VERSION = "0.43.2"
CPM_URL = (
    "https://github.com/cpm-cmake/CPM.cmake/releases/download/"
    f"v{CPM_VERSION}/CPM.cmake"
)
CPM_SHA256 = "49a3bef91ceb65bb66d57255e12d1ffd22abc2f6408fa9fe4534c544a2f232aa"
CPM_BOOTSTRAP_MARKER = "# pycmkr: lazy CPM bootstrap"
