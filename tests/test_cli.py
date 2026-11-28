"""CLI smoke tests for verdict presentation."""

from __future__ import annotations

import sys
sys.path.insert(0, "sweep")

from typer.testing import CliRunner

from sweep import cli
from sweep.models import Flag, Verdict
from sweep.scan import ScanReport


def test_scan_renders_every_verdict_without_color_errors(monkeypatch):
    flags = [Flag(id=i, name=f"flag_{i}", verdict=verdict, evidence=["fixture evidence"])
             for i, verdict in enumerate(Verdict, start=1)]
    monkeypatch.setattr(cli, "scan_project", lambda *_args, **_kwargs: ScanReport(flags=flags))
    result = CliRunner().invoke(cli.app, ["scan", "--token", "test", "--min-age-days", "0"])
    assert result.exit_code == 0, repr(result.exception)
    assert "SKIPPED" in result.output
    assert "ON_EVERYWHERE" in result.output
