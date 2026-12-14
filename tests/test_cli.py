"""Tests for CLI parsing and dispatch."""

import json
import sys

from pycmkr import cli


def test_main_parses_test_target(tmp_path, monkeypatch):
    config = {
        "build_dir": "build",
        "default_test_target": "unit_tests",
        "test_targets": ["unit_tests"],
        "dependency_file": "dependencies.cmake",
        "dependency_local_function": "project_add_local_dependency",
        "dependency_fetch_function": "project_add_fetch_dependency",
        "project": {
            "name": "Demo",
            "languages": ["C"],
            "min_cmake": "3.10",
            "c_standard": "23",
            "main_target": "main",
            "main_sources": ["main.c"],
            "test_targets": [{"name": "unit_tests", "sources": ["unit_tests.c"]}],
        },
    }
    config_path = tmp_path / "build_config.json"
    config_path.write_text(json.dumps(config), encoding="utf-8")

    monkeypatch.chdir(tmp_path)

    targets = {}

    def fake_ensure_configured(resolved_config, compiler=None):
        return 0

    def fake_run_tests(resolved_config, target_list):
        targets["value"] = target_list
        return 0

    monkeypatch.setattr(cli, "ensure_configured", fake_ensure_configured)
    monkeypatch.setattr(cli, "run_tests", fake_run_tests)
    monkeypatch.setattr(sys, "argv", ["pycmkr", "test", "--target", "unit_tests"])

    result = cli.main()

    assert result == 0
    assert targets["value"] == ["unit_tests"]


def test_main_without_arguments_shows_usage(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["pycmkr"])

    assert cli.main() == 2
    assert "usage: pycmkr" in capsys.readouterr().out


def test_main_help_exits_zero(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["pycmkr", "help"])

    assert cli.main() == 0
    assert "commands:" in capsys.readouterr().out


def test_main_unknown_command(tmp_path, monkeypatch, capsys):
    (tmp_path / "build_config.json").write_text("{}", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "argv", ["pycmkr", "definitely-not-a-command"])

    assert cli.main() == 2
    assert "unknown command" in capsys.readouterr().err


def test_parse_global_options_collects_config_and_compiler():
    status, compiler, config_path, args = cli.parse_global_options(
        ["--config", "custom.json", "--cc=gcc", "build", "--", "--verbose"]
    )

    assert status == 0
    assert compiler == "gcc"
    assert config_path == "custom.json"
    assert args == ["build", "--", "--verbose"]


def test_parse_global_options_requires_values():
    status, compiler, config_path, args = cli.parse_global_options(["--cc"])

    assert status == 2
    assert compiler is None
    assert config_path is None
    assert args == []
