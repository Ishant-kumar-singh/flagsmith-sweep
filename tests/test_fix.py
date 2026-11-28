"""Isolated integration coverage for the ``sweep fix --apply`` workflow."""

from __future__ import annotations

import base64
import os
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest
from typer.testing import CliRunner

import sys
sys.path.insert(0, "sweep")

from sweep import cli, fix
from sweep.models import Flag, Usage, Verdict
from sweep.scan import ScanReport


def _git(root: Path, *args: str) -> str:
    result = subprocess.run(["git", *args], cwd=root, text=True, capture_output=True)
    assert result.returncode == 0, result.stderr
    return result.stdout.strip()


@pytest.mark.skipif(subprocess.call(["git", "--version"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) != 0,
                    reason="git is required for the fix workflow")
def test_fix_apply_pushes_branch_and_opens_detailed_pr(monkeypatch, tmp_path: Path):
    bare = tmp_path / "origin.git"
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(tmp_path, "init", "--bare", "--initial-branch=main", str(bare))
    _git(repo, "init", "--initial-branch=main")
    _git(repo, "config", "user.name", "Sweep Test")
    _git(repo, "config", "user.email", "sweep-test@example.invalid")

    source_path = repo / "checkout.js"
    source_path.write_text(
        'if (flagsmith.hasFeature("show_new_checkout")) { newCheckout(); } else { oldCheckout(); }\n'
        'if (!flagsmith.hasFeature("legacy_banner")) { hideBanner(); } else { showBanner(); }\n'
        'if (flagsmith.hasFeature("show_new_checkout") && user.isStaff) { audit(); }\n',
        encoding="utf-8",
    )
    _git(repo, "add", "checkout.js")
    _git(repo, "commit", "-m", "Add sample flag usage")
    # Copy Git objects and update refs directly; no shell-backed transport is needed.
    shutil.copytree(repo / ".git" / "objects", bare / "objects", dirs_exist_ok=True,
                    copy_function=shutil.copyfile)

    github_remote = "https://github.com/fake-owner/flagsmith-fix-smoke.git"
    _git(repo, "remote", "add", "origin", github_remote)
    initial_sha = _git(repo, "rev-parse", "HEAD")
    _git(bare, "update-ref", "refs/heads/main", initial_sha)

    on_flag = Flag(id=1, name="show_new_checkout", verdict=Verdict.ON_EVERYWHERE,
                   evidence=["enabled in every environment"])
    off_flag = Flag(id=2, name="legacy_banner", verdict=Verdict.OFF_EVERYWHERE,
                    evidence=["disabled in every environment"])
    unsure_flag = Flag(id=3, name="beta_feature", verdict=Verdict.UNSURE,
                       evidence=["segment override present"])
    report = ScanReport(
        flags=[on_flag, off_flag, unsure_flag],
        usages={
            on_flag.name: [
                Usage(str(source_path), 1, 1, "if_else", on_flag.name, "javascript"),
                Usage(str(source_path), 3, 3, "other", on_flag.name, "javascript"),
            ],
            off_flag.name: [Usage(str(source_path), 2, 2, "if_else", off_flag.name, "javascript")],
            unsure_flag.name: [],
        },
    )
    monkeypatch.setattr(cli, "scan_project", lambda *_args, **_kwargs: report)

    pr_requests: list[dict] = []
    monkeypatch.setattr(fix.requests, "get", lambda *_args, **_kwargs: SimpleNamespace(
        status_code=200, text="", json=lambda: {"default_branch": "main"}
    ))
    monkeypatch.setattr(fix.requests, "post", lambda *_args, **kwargs: (
        pr_requests.append(kwargs["json"]) or SimpleNamespace(
            status_code=201, text="", json=lambda: {"html_url": "https://github.com/fake-owner/flagsmith-fix-smoke/pull/1"}
        )
    ))

    original_run = fix.subprocess.run
    push_envs: list[dict[str, str]] = []
    push_commands: list[list[str]] = []

    def capture_run(command, **kwargs):
        if command[:2] == ["git", "fetch"]:
            # Model the remote's main ref without invoking Git's shell-backed transport.
            base_sha = _git(bare, "rev-parse", "refs/heads/main")
            (repo / ".git" / "FETCH_HEAD").write_text(
                f"{base_sha}\t\tbranch '{command[-1]}' of {github_remote}\n", encoding="utf-8"
            )
            return subprocess.CompletedProcess(command, 0, "", "")
        if command[:2] == ["git", "push"]:
            push_commands.append(command)
            push_envs.append(kwargs["env"] or os.environ.copy())
            branch_name = command[-1]
            commit_sha = _git(repo, "rev-parse", "HEAD")
            shutil.copytree(repo / ".git" / "objects", bare / "objects", dirs_exist_ok=True,
                            copy_function=shutil.copyfile)
            _git(bare, "update-ref", f"refs/heads/{branch_name}", commit_sha)
            return subprocess.CompletedProcess(command, 0, "", "")
        return original_run(command, **kwargs)

    monkeypatch.setattr(fix.subprocess, "run", capture_run)
    # Keep the actual origin parse on GitHub while simulating transport with Git plumbing.
    original_fix_git = fix._git

    def smoke_git(root_arg, *args, **kwargs):
        if args == ("remote", "get-url", "origin"):
            return github_remote
        return original_fix_git(root_arg, *args, **kwargs)

    monkeypatch.setattr(fix, "_git", smoke_git)

    result = CliRunner().invoke(cli.app, [
        "fix", "--repo", str(repo), "--project-id", "1", "--api-url", "http://localhost:8000/api/v1/",
        "--token", "local-test-token", "--min-age-days", "0", "--apply", "--github-token", "smoke-secret",
        "--branch", "flagsmith-sweep/fix-smoke",
    ])
    assert result.exit_code == 0, result.output
    assert "Pull request created:" in result.output
    assert "show_new_checkout" in source_path.read_text(encoding="utf-8")
    rewritten = source_path.read_text(encoding="utf-8")
    assert "newCheckout()" in rewritten and "oldCheckout()" not in rewritten
    assert "hideBanner()" in rewritten and "showBanner()" not in rewritten
    assert "user.isStaff" in rewritten  # unsupported compound condition is preserved

    assert _git(repo, "branch", "--show-current") == "flagsmith-sweep/fix-smoke"
    assert _git(repo, "log", "-1", "--format=%s") == "Remove retired Flagsmith flag code"
    assert _git(bare, "branch", "--list", "flagsmith-sweep/fix-smoke") == "flagsmith-sweep/fix-smoke"
    assert len(pr_requests) == 1
    pr = pr_requests[0]
    assert pr["head"] == "flagsmith-sweep/fix-smoke" and pr["base"] == "main"
    body = pr["body"]
    assert "show_new_checkout — ON_EVERYWHERE" in body
    assert "enabled in every environment" in body
    assert "legacy_banner — OFF_EVERYWHERE" in body
    assert "Files changed" in body and "checkout.js" in body
    assert "Needs human review" in body and "unsupported condition pattern" in body
    assert body.count("unsupported condition pattern") == 1
    assert "beta_feature — UNSURE" in body and "segment override present" in body

    expected_auth = base64.b64encode(b"x-access-token:smoke-secret").decode("ascii")
    assert len(push_envs) == 1
    assert push_commands == [["git", "push", "--set-upstream", "origin", "flagsmith-sweep/fix-smoke"]]
    assert any(expected_auth in value for key, value in push_envs[0].items() if key.startswith("GIT_CONFIG_VALUE_"))
    assert all("smoke-secret" not in arg for arg in ["git", "push", "--set-upstream", "origin"])
