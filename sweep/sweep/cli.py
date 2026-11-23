"""Flagsmith Sweep CLI."""

from __future__ import annotations

import typer

from .api import FlagsmithClient
from .models import Verdict
from .scan import ScanConfig, scan_project

app = typer.Typer(add_completion=False, help="Retire dead Flagsmith flag code with tree-sitter.")

VERDICT_COLOR = {
    Verdict.ON_EVERYWHERE: "green",
    Verdict.OFF_EVERYWHERE: "green",
    Verdict.EXPERIMENT_WINNER: "cyan",
    Verdict.UNSURE: "yellow",
    Verdict.SKIPPED: "dim",
}


@app.command()
def scan(
    repo: str = typer.Option(".", "--repo", help="Repository root to scan for flag usages."),
    project_id: int | None = typer.Option(None, "--project-id", help="Flagsmith project id (default: first project)."),
    api_url: str = typer.Option("http://localhost:8000/api/v1/", "--api-url"),
    master_key: str = typer.Option("", "--master-key", help='Master API key, e.g. "Api-Key <KEY>".'),
    token: str = typer.Option("", "--token", help="Auth token."),
    min_age_days: int = typer.Option(30, "--min-age-days", help="Ignore flags younger than this many days."),
):
    """Classify flags and find their usages (read-only, dry-run)."""
    client = FlagsmithClient(base_url=api_url, master_key=master_key or None, token=token or None)
    cfg = ScanConfig(project_id=project_id, repo_root=repo, min_age_days=min_age_days)
    report = scan_project(client, project_id, cfg)

    if report.errors:
        for e in report.errors:
            typer.echo(f"  error: {e}")
        raise typer.Exit(code=2)

    if not report.flags:
        typer.echo("No flags found.")
        return

    typer.echo("\nFlag Verdict                        Evidence")
    for flag in report.flags:
        color = VERDICT_COLOR.get(flag.verdict, "white")
        verdict = typer.style(flag.verdict.value, fg=color)
        usages = report.usages.get(flag.name, [])
        usage_note = f"  ({len(usages)} usage(s))" if usages else ""
        typer.echo(f"  {flag.name:<26} {verdict:<28} {'; '.join(flag.evidence)[:70]}{usage_note}")

    summary = {}
    for f in report.flags:
        summary[f.verdict.value] = summary.get(f.verdict.value, 0) + 1
    typer.echo("\nSummary: " + ", ".join(f"{k}={v}" for k, v in summary.items()))
    typer.echo("Dry-run only — nothing was modified.")


if __name__ == "__main__":
    app()
