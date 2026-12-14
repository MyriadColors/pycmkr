"""Tests for git URL, dependency name and ref validation."""

from pycmkr.git_url import validate_git_url


def test_validate_git_url_accepts_valid_https():
    is_valid, error_msg = validate_git_url("https://github.com/user/repo.git")
    assert is_valid is True
    assert error_msg is None


def test_validate_git_url_accepts_valid_ssh():
    is_valid, error_msg = validate_git_url("git@github.com:user/repo.git")
    assert is_valid is True
    assert error_msg is None


def test_validate_git_url_rejects_http():
    is_valid, error_msg = validate_git_url("http://github.com/user/repo.git")
    assert is_valid is False
    assert error_msg is not None
    assert "HTTPS" in error_msg


def test_validate_git_url_rejects_semicolon():
    is_valid, error_msg = validate_git_url(
        "https://github.com/user/repo.git;rm -rf /"
    )
    assert is_valid is False
    assert error_msg is not None
    assert ";" in error_msg


def test_validate_git_url_rejects_hash():
    is_valid, error_msg = validate_git_url("https://github.com/user/repo.git#evil")
    assert is_valid is False
    assert error_msg is not None
    assert "#" in error_msg


def test_validate_git_url_rejects_query_string():
    is_valid, error_msg = validate_git_url(
        "https://github.com/user/repo.git?ref=main"
    )
    assert is_valid is False
    assert error_msg is not None
    assert "?" in error_msg


def test_validate_git_url_rejects_braces():
    is_valid, error_msg = validate_git_url(
        "https://github.com/user/repo.git${CMD}"
    )
    assert is_valid is False
    assert error_msg is not None
    assert "{" in error_msg or "variable expansion" in error_msg


def test_validate_git_url_rejects_backticks():
    is_valid, error_msg = validate_git_url("https://github.com/user/repo.git`cmd`")
    assert is_valid is False
    assert error_msg is not None
    assert "`" in error_msg


def test_validate_git_url_rejects_pipe():
    is_valid, error_msg = validate_git_url("https://github.com/user/repo.git|cmd")
    assert is_valid is False
    assert error_msg is not None
    assert "|" in error_msg


def test_validate_git_url_accepts_github_url_without_git():
    is_valid, error_msg = validate_git_url("https://github.com/user/repo")
    assert is_valid is True
    assert error_msg is None


def test_validate_git_url_rejects_malformed_github_path():
    is_valid, error_msg = validate_git_url("https://github.com/user")
    assert is_valid is False
    assert error_msg is not None
    assert "format" in error_msg.lower()
