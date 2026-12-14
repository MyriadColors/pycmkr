"""Tests for console output and subprocess helpers."""

from pycmkr.console import run_cmd


def test_run_cmd_reports_missing_command(capsys):
    assert run_cmd(["pycmkr-definitely-not-a-command"]) == 127
    assert "command not found" in capsys.readouterr().err
