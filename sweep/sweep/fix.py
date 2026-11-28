"""Plan and publish a safe dead-flag cleanup pull request."""

from __future__ import annotations

import difflib
import base64
import os
import re
import subprocess
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

import requests

from .models import Flag, Verdict
from .rewrite import apply_edits, rewrite_source
from .scan import ScanReport
from .repo import EXT_LANGUAGE


@dataclass
class FixPlan:
    changes: dict[Path, str] = field(default_factory=dict)
    transformed: dict[str, int] = field(default_factory=dict)
    needs_human: list[str] = field(default_factory=list)


def build_fix_plan(repo_root: str | Path, report: ScanReport) -> FixPlan:
    """Rewrite supported usages for flags with a safe, conclusive verdict."""
    root = Path(repo_root).resolve()
    contents: dict[Path, str] = {}
    plan = FixPlan()
    processed: set[tuple[str, Path]] = set()
    eligible = (Verdict.ON_EVERYWHERE, Verdict.OFF_EVERYWHERE, Verdict.EXPERIMENT_WINNER)
    for flag in report.flags:
        if flag.verdict not in eligible:
            continue
        usages = report.usages.get(flag.name, [])
        if not usages:
            continue
        if flag.verdict is Verdict.EXPERIMENT_WINNER:
            plan.needs_human.append(
                f"{flag.name}: winner {flag.winner!r} is known, but variant-aware rewrites are not supported yet"
            )
            continue
        for usage in usages:
            path = Path(usage.path).resolve()
            try:
                path.relative_to(root)
            except ValueError:
                plan.needs_human.append(f"{flag.name}: usage is outside repository: {usage.path}")
                continue
            key = (flag.name, path)
            if key in processed:
                continue
            processed.add(key)
            if path not in contents:
                try:
                    with path.open("r", encoding="utf-8", newline="") as source_file:
                        contents[path] = source_file.read()
                except (OSError, UnicodeError) as exc:
                    plan.needs_human.append(f"{flag.name}: cannot read {path.relative_to(root)}: {exc}")
                    continue
            language = EXT_LANGUAGE.get(path.suffix.lower())
            if language is None:
                plan.needs_human.append(f"{flag.name}: unsupported file type: {path.relative_to(root)}")
                continue
            result = rewrite_source(contents[path], language, flag.name, flag.verdict)
            if result.edits:
                contents[path] = apply_edits(contents[path], result.edits)
                plan.transformed[flag.name] = plan.transformed.get(flag.name, 0) + result.transformed_count
            plan.needs_human.extend(f"{flag.name} {path.relative_to(root)}: {note}" for note in result.needs_human)

    plan.changes = {
        path: text for path, text in contents.items()
        if _read_source(path) != text
    }
    return plan


def _read_source(path: Path) -> str:
    with path.open("r", encoding="utf-8", newline="") as source_file:
        return source_file.read()


def unified_diff(path: Path, new_text: str, root: Path) -> str:
    old_text = _read_source(path)
    return "".join(difflib.unified_diff(
        old_text.splitlines(keepends=True), new_text.splitlines(keepends=True),
        fromfile=f"a/{path.relative_to(root).as_posix()}",
        tofile=f"b/{path.relative_to(root).as_posix()}",
    ))


def _git(root: Path, *args: str, extra_env: dict[str, str] | None = None) -> str:
    env = None
    if extra_env:
        env = os.environ.copy()
        env.update(extra_env)
    proc = subprocess.run(["git", *args], cwd=root, text=True, capture_output=True, env=env)
    if proc.returncode:
        raise RuntimeError(proc.stderr.strip() or proc.stdout.strip() or f"git {' '.join(args)} failed")
    return proc.stdout.strip()


def _github_git_auth_env(token: str) -> dict[str, str]:
    """Supply GitHub HTTPS auth to git without putting the token in argv/config."""
    try:
        index = int(os.environ.get("GIT_CONFIG_COUNT", "0"))
    except ValueError:
        index = 0
    credential = base64.b64encode(f"x-access-token:{token}".encode("utf-8")).decode("ascii")
    return {
        "GIT_CONFIG_COUNT": str(index + 1),
        f"GIT_CONFIG_KEY_{index}": "http.https://github.com/.extraheader",
        f"GIT_CONFIG_VALUE_{index}": f"AUTHORIZATION: basic {credential}",
    }


def _github_slug(remote: str) -> str:
    remote = remote.strip()
    match = re.match(r"git@github\.com:([^/]+/[^/]+?)(?:\.git)?$", remote)
    if match:
        return match.group(1)
    parsed = urlparse(remote)
    if parsed.hostname and parsed.hostname.lower() == "github.com":
        slug = parsed.path.strip("/")
        return slug[:-4] if slug.endswith(".git") else slug
    raise RuntimeError("origin must point to a GitHub repository (or pass a GitHub remote as origin)")


def publish_fix(
    repo_root: str | Path,
    report: ScanReport,
    plan: FixPlan,
    *,
    token: str,
    base: str | None = None,
    branch: str | None = None,
) -> str:
    """Commit the plan on a fresh branch, push it, and open a GitHub PR."""
    root = Path(repo_root).resolve()
    if not token:
        raise RuntimeError("GitHub token is required for --apply (set GITHUB_TOKEN or pass --github-token)")
    if not plan.changes:
        raise RuntimeError("no supported source changes to publish")
    if _git(root, "status", "--porcelain"):
        raise RuntimeError("working tree is not clean; commit or stash changes before using --apply")

    slug = _github_slug(_git(root, "remote", "get-url", "origin"))
    api = f"https://api.github.com/repos/{slug}"
    headers = {"Accept": "application/vnd.github+json", "Authorization": f"Bearer {token}", "X-GitHub-Api-Version": "2022-11-28"}
    try:
        response = requests.get(api, headers=headers, timeout=30)
    except requests.RequestException as exc:
        raise RuntimeError(f"GitHub repository lookup failed: {exc}") from exc
    if response.status_code >= 400:
        raise RuntimeError(f"GitHub repository lookup failed ({response.status_code}): {response.text[:300]}")
    repo_info = response.json()
    base = base or repo_info.get("default_branch") or "main"

    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    branch = branch or f"flagsmith-sweep/cleanup-{stamp}"
    if _git(root, "branch", "--list", branch):
        raise RuntimeError(f"local branch already exists: {branch}")
    _git(root, "fetch", "origin", base)
    _git(root, "switch", "--create", branch, "FETCH_HEAD")
    try:
        for path, text in plan.changes.items():
            with path.open("w", encoding="utf-8", newline="") as source_file:
                source_file.write(text)
        relpaths = [path.relative_to(root).as_posix() for path in plan.changes]
        _git(root, "add", "--", *relpaths)
        _git(root, "commit", "-m", "Remove retired Flagsmith flag code")
        _git(root, "push", "--set-upstream", "origin", branch, extra_env=_github_git_auth_env(token))
    except Exception:
        raise

    body = build_pr_body(report, plan, root)
    try:
        response = requests.post(
            f"{api}/pulls", headers=headers,
            json={"title": "Remove retired Flagsmith flag code", "head": branch, "base": base, "body": body}, timeout=30,
        )
    except requests.RequestException as exc:
        raise RuntimeError(f"Branch pushed as {branch}, but GitHub PR creation failed: {exc}") from exc
    if response.status_code >= 400:
        raise RuntimeError(f"Branch pushed as {branch}, but GitHub PR creation failed ({response.status_code}): {response.text[:300]}")
    return response.json().get("html_url", "")


def build_pr_body(report: ScanReport, plan: FixPlan, root: Path) -> str:
    lines = ["## Flagsmith Sweep cleanup", "", "Sweep classified these flags and removed supported dead-code branches.", "", "### Verdicts and evidence"]
    for flag in report.flags:
        evidence = "; ".join(flag.evidence) or "No additional evidence"
        lines.append(f"- **{flag.name} — {flag.verdict.value}**: {evidence}")
    lines.extend(["", "### Files changed"])
    lines.extend(f"- `{p.relative_to(root).as_posix()}`" for p in sorted(plan.changes))
    if not plan.changes:
        lines.append("- None")
    lines.extend(["", "### Needs human review"])
    lines.extend(f"- {item}" for item in plan.needs_human)
    if not plan.needs_human:
        lines.append("- None detected by the supported-pattern scanner.")
    lines.extend(["", "Please review this diff before merging. Sweep does not merge pull requests automatically."])
    return "\n".join(lines)
