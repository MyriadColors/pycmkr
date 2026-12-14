"""Dependency name, ref and git URL validation."""

from pathlib import Path
from typing import Optional
from urllib.parse import urlsplit


def github_owner_and_repo(path: str) -> Optional[tuple[str, str]]:
    """Parse ``/<owner>/<repo>[.git]`` into its owner and repository parts."""
    segments = [segment for segment in path.split("/") if segment]
    if len(segments) != 2:
        return None
    owner, repo = segments
    if repo.endswith(".git"):
        repo = repo[:-4]
    if not owner or not repo:
        return None
    return (owner, repo)


def _validate_https_git_url(url: str) -> tuple[bool, Optional[str]]:
    parsed = urlsplit(url)
    if parsed.scheme != "https" or not parsed.netloc:
        return (False, "URL must be a valid HTTPS URL")
    if parsed.query or parsed.fragment:
        return (False, "URL must not contain a query string or fragment")
    host = (parsed.hostname or "").lower()
    if host == "github.com" and github_owner_and_repo(parsed.path) is None:
        return (
            False,
            "GitHub URL must be in format 'https://github.com/{owner}/{repo}.git'",
        )
    return (True, None)


def _validate_ssh_git_url(url: str) -> tuple[bool, Optional[str]]:
    rest = url[len("git@"):]
    separator = rest.find(":")
    if separator < 0:
        return (
            False,
            "SSH URL must be in format 'git@host:{owner}/{repo}.git'",
        )
    host = rest[:separator].lower()
    path = rest[separator + 1:]
    if host == "github.com" and github_owner_and_repo(path) is None:
        return (
            False,
            "GitHub SSH URL must be in format 'git@github.com:{owner}/{repo}.git'",
        )
    return (True, None)


def validate_git_url(url: str) -> tuple[bool, Optional[str]]:
    """Validate git URL for security and format."""
    dangerous_chars = [";", "#", "?", "{", "}", "`", "&", "|", ">", "<", "\\"]
    for char in dangerous_chars:
        if char in url:
            return False, f"URL must not contain '{char}'"

    if "${" in url:
        return False, "URL must not contain variable expansion patterns"

    if "http://" in url:
        return False, "URL must use HTTPS, not HTTP"

    url_lower = url.lower()
    if url_lower.startswith("https://"):
        return _validate_https_git_url(url)
    if url_lower.startswith("git@"):
        return _validate_ssh_git_url(url)
    return False, "URL must start with 'https://' or 'git@'"


_ALLOWED_DEP_NAME_CHARS = set(
    "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_.-"
)


def dep_name_problem(name: str) -> Optional[str]:
    for char in name:
        if char not in _ALLOWED_DEP_NAME_CHARS:
            return (
                "dependency name may only contain letters, digits, "
                f"'_', '.' and '-' (got {char!r})"
            )
    return None


def ref_problem(value: str) -> Optional[str]:
    for char in ("\n", "\r", ";", "#", '"'):
        if char in value:
            return "tag/branch contains invalid characters"
    return None


def git_url_problem(url: str) -> Optional[str]:
    is_valid, message = validate_git_url(url)
    if is_valid:
        return None
    return message or "URL is not valid"


def cpm_source_problem(source: str) -> Optional[str]:
    lowered = source.lower()
    if "://" in lowered or lowered.startswith("git@"):
        return git_url_problem(source)
    if not (
        source.startswith("./")
        or source.startswith("../")
        or Path(source).expanduser().is_absolute()
    ):
        return (
            "dependency source must be a git URL or a path starting with "
            "'./', '../' or '/'"
        )
    if not Path(source).expanduser().exists():
        return f"dependency path does not exist: {source}"
    return None
