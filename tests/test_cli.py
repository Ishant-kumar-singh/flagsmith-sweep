"""CLI smoke tests for verdict presentation."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, "sweep")

from typer.testing import CliRunner

from sweep import cli
from sweep.models import Flag, Usage, Verdict
from sweep.scan import ScanReport


def test_scan_plain_output_matches_golden(monkeypatch):
    flags = [Flag(id=i, name=f"flag_{i}", verdict=verdict, evidence=["fixture evidence"])
             for i, verdict in enumerate(Verdict, start=1)]
    report = ScanReport(
        flags=flags,
        usages={"flag_1": [Usage("checkout.js", 1, 1, "if_else", "flag_1", "javascript")]},
    )
    monkeypatch.setattr(cli, "scan_project", lambda *_args, **_kwargs: report)
    result = CliRunner().invoke(cli.app, ["scan", "--token", "test", "--min-age-days", "0"])
    assert result.exit_code == 0, repr(result.exception)
    golden = Path(__file__).parent / "golden" / "scan_plain" / "output.txt"
    assert result.output == golden.read_text(encoding="utf-8")
    assert "\x1b[" not in result.output
