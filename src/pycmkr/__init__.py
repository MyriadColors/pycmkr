"""pycmkr package."""

import importlib.metadata

# The installed distribution metadata is the only source of the version;
# pyproject's `version` field is the literal it is built from.
_UNKNOWN_VERSION = "0+unknown"


def _installed_version() -> str:
    try:
        return importlib.metadata.version("pycmkr")
    except importlib.metadata.PackageNotFoundError:
        return _UNKNOWN_VERSION


__version__ = _installed_version()
