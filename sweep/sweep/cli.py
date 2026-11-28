"""Flagsmith Sweep CLI."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import typer
from rich.console import Console
from rich.table import Table
from rich.text import Text

from .api import FlagsmithClient
from .fix import build_fix_plan, publish_fix, unified_diff
from .models import Verdict
from .retire import retire_feature
from .scan import ScanConfig, scan_project

app = typer.Typer(add_completion=False, help="Retire dead Flagsmith flag code with tree-sitter.")

VERDICT_COLOR = {
    Verdict.ON_EVERYWHERE: "green",
    Verdict.OFF_EVERYWHERE: "green",
    Verdict.EXPERIMENT_WINNER: "cyan",
    Verdict.UNSURE: "yellow",
    Verdict.SKIPPED: "bright_black",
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

    if sys.stdout.isatty():
        table = Table(show_header=True, header_style="bold", pad_edge=False)
        table.add_column("Verdict", no_wrap=True)
        table.add_column("Flag", no_wrap=True)
        table.add_column("Usages", justify="right", no_wrap=True)
        table.add_column("Reason", overflow="fold")
        for flag in report.flags:
            color = VERDICT_COLOR.get(flag.verdict, "white")
            usages = report.usages.get(flag.name, [])
            table.add_row(
                Text(flag.verdict.value, style=color),
                flag.name,
                str(len(usages)),
                "; ".join(flag.evidence),
            )
        Console(file=sys.stdout).print(table)
    else:
        # Keep stable, plain output for redirected streams, CI, and test capture.
        typer.echo("\nFlag Verdict                        Evidence")
        for flag in report.flags:
            verdict = flag.verdict.value
            usages = report.usages.get(flag.name, [])
            usage_note = f"  ({len(usages)} usage(s))" if usages else ""
            typer.echo(f"  {flag.name:<26} {verdict:<28} {'; '.join(flag.evidence)[:70]}{usage_note}")

    summary = {}
    for f in report.flags:
        summary[f.verdict.value] = summary.get(f.verdict.value, 0) + 1
    typer.echo("\nSummary: " + ", ".join(f"{k}={v}" for k, v in summary.items()))
    typer.echo("Dry-run only — nothing was modified.")


@app.command()
def fix(
    repo: str = typer.Option(".", "--repo", help="Repository root to scan and rewrite."),
    project_id: int | None = typer.Option(None, "--project-id", help="Flagsmith project id (default: first project)."),
    api_url: str = typer.Option("http://localhost:8000/api/v1/", "--api-url"),
    master_key: str = typer.Option("", "--master-key", help='Master API key, e.g. "Api-Key <KEY>".'),
    token: str = typer.Option("", "--token", help="Flagsmith auth token."),
    min_age_days: int = typer.Option(30, "--min-age-days", help="Ignore flags younger than this many days."),
    apply: bool = typer.Option(False, "--apply", help="Write a branch, push it, and open a GitHub pull request."),
    github_token: str = typer.Option("", "--github-token", envvar="GITHUB_TOKEN", help="GitHub token (or set GITHUB_TOKEN)."),
    base: str = typer.Option("", "--base", help="GitHub PR base branch (default: repository default)."),
    branch: str = typer.Option("", "--branch", help="Name for the cleanup branch."),
):
    """Plan dead-code rewrites; --apply publishes them as a GitHub pull request."""
    root = Path(repo).resolve()
    client = FlagsmithClient(base_url=api_url, master_key=master_key or None, token=token or None)
    cfg = ScanConfig(project_id=project_id, repo_root=str(root), min_age_days=min_age_days)
    report = scan_project(client, project_id, cfg)
    if report.errors:
        for error in report.errors:
            typer.echo(f"error: {error}", err=True)
        raise typer.Exit(code=2)

    plan = build_fix_plan(root, report)
    if not plan.changes:
        typer.echo("No supported dead-code rewrites found.")
    else:
        typer.echo(f"Planned {sum(plan.transformed.values())} rewrite(s) in {len(plan.changes)} file(s):")
        for path, new_text in sorted(plan.changes.items()):
            diff = unified_diff(path, new_text, root)
            if diff:
                typer.echo(diff, nl=False)
    if plan.needs_human:
        typer.echo("\nNeeds human review:")
        for item in plan.needs_human:
            typer.echo(f"  - {item}")
    if not apply:
        typer.echo("Dry-run only — nothing was modified. Use --apply to publish a pull request.")
        return
    try:
        url = publish_fix(root, report, plan, token=github_token or os.environ.get("GITHUB_TOKEN", ""), base=base or None, branch=branch or None)
    except (RuntimeError, OSError) as error:
        typer.echo(f"error: {error}", err=True)
        raise typer.Exit(code=2)
    typer.echo(f"Pull request created: {url}")


@app.command()
def retire(
    project_id: int = typer.Option(..., "--project-id", help="Flagsmith project id."),
    feature_id: int = typer.Option(..., "--feature-id", help="Flagsmith feature id to retire."),
    pr_url: str = typer.Option(..., "--pr-url", help="Merged Flagsmith Sweep cleanup PR URL."),
    api_url: str = typer.Option("http://localhost:8000/api/v1/", "--api-url"),
    master_key: str = typer.Option("", "--master-key", help='Master API key, e.g. "Api-Key <KEY>".'),
    token: str = typer.Option("", "--token", help="Flagsmith auth token."),
    github_token: str = typer.Option("", "--github-token", envvar="GITHUB_TOKEN", help="GitHub token (or set GITHUB_TOKEN)."),
    confirm: bool = typer.Option(False, "--confirm", help="Confirm deletion after the cleanup PR has merged."),
):
    """Delete a Flagsmith flag only after its named cleanup PR is merged."""
    client = FlagsmithClient(base_url=api_url, master_key=master_key or None, token=token or None)
    try:
        name = retire_feature(
            client, project_id=project_id, feature_id=feature_id, pr_url=pr_url,
            github_token=github_token or os.environ.get("GITHUB_TOKEN", ""), confirmed=confirm,
        )
    except (RuntimeError, OSError) as error:
        typer.echo(f"error: {error}", err=True)
        raise typer.Exit(code=2)
    typer.echo(f"Retired Flagsmith flag: {name} (feature id {feature_id})")


if __name__ == "__main__":
    app()
