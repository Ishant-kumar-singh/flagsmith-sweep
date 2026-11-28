"""Run the complete local Sweep demo with a simulated GitHub PR and merge."""

from __future__ import annotations

import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "sweep"))

import requests
from typer.testing import CliRunner

from sweep import cli, fix, retire
from sweep.api import FlagsmithClient
from sweep.scan import ScanConfig, scan_project
from sweep.fix import build_fix_plan

BASE = os.environ.get("FLAGSMITH_API_URL", "http://localhost:8000/api/v1/")
EMAIL = os.environ.get("FLAGSMITH_BOOTSTRAP_EMAIL", "admin@example.com")
PASSWORD = os.environ.get("FLAGSMITH_BOOTSTRAP_PASSWORD", "supersecret123")
DEMO_OWNER = os.environ.get("SWEEP_DEMO_OWNER", "Ishant-kumar-singh")
DEMO_REPO = os.environ.get("SWEEP_DEMO_REPO", "sweep-demo-app")
DEMO_BASE_BRANCH = os.environ.get("SWEEP_DEMO_BASE_BRANCH", "main")
DEMO_BRANCH = os.environ.get("SWEEP_DEMO_BRANCH", "flagsmith-sweep/demo")
SAMPLE_APP = Path(os.environ.get("SWEEP_DEMO_APP_PATH", str(ROOT / "demo" / "sample_app"))).resolve()
GITHUB_REMOTE = f"https://github.com/{DEMO_OWNER}/{DEMO_REPO}.git"
GITHUB_REPOSITORY_API = f"https://api.github.com/repos/{DEMO_OWNER}/{DEMO_REPO}"
FAKE_PR_URL = f"https://github.com/{DEMO_OWNER}/{DEMO_REPO}/pull/1"
DEMO_PROJECT = "Sweep Demo"


def run(command: list[str], *, cwd: Path | None = None, capture: bool = False) -> subprocess.CompletedProcess:
    result = subprocess.run(command, cwd=cwd or ROOT, text=True, capture_output=capture)
    if result.returncode:
        raise RuntimeError(f"command failed ({result.returncode}): {' '.join(command)}")
    return result


def git(cwd: Path, *args: str) -> str:
    result = subprocess.run(["git", *args], cwd=cwd, text=True, capture_output=True)
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or f"git {' '.join(args)} failed")
    return result.stdout.strip()


def login() -> tuple[FlagsmithClient, str]:
    response = requests.post(BASE + "auth/login/", json={"email": EMAIL, "password": PASSWORD}, timeout=30)
    response.raise_for_status()
    token = response.json().get("key")
    if not token:
        raise RuntimeError("Flagsmith login returned no token; check FLAGSMITH_BOOTSTRAP_EMAIL/PASSWORD")
    return FlagsmithClient(base_url=BASE, token=token), token


def flagsmith_api_is_reachable() -> bool:
    """Avoid starting a second Compose stack when the configured API is up."""
    parsed = urlsplit(BASE)
    if not parsed.hostname:
        return False
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    try:
        with socket.create_connection((parsed.hostname, port), timeout=2):
            return True
    except OSError:
        return False


def project_id_for(client: FlagsmithClient) -> int:
    projects = client.list_projects()
    project = next((item for item in projects if item.get("name") == DEMO_PROJECT), None)
    if project is None:
        raise RuntimeError(f"the {DEMO_PROJECT!r} project was not created by seed/seed.py")
    return int(project["id"])


def prepare_repo(parent: Path) -> tuple[Path, Path]:
    bare = parent / "origin.git"
    repo = parent / "sample-repo"
    if not SAMPLE_APP.is_dir():
        raise RuntimeError(f"sample app folder does not exist: {SAMPLE_APP}")
    shutil.copytree(
        SAMPLE_APP,
        repo,
        ignore=shutil.ignore_patterns(".git", ".venv", "venv", "node_modules", "__pycache__", ".pytest_cache"),
    )
    git(parent, "init", "--bare", f"--initial-branch={DEMO_BASE_BRANCH}", str(bare))
    git(repo, "init", f"--initial-branch={DEMO_BASE_BRANCH}")
    git(repo, "config", "user.name", "Sweep Demo")
    git(repo, "config", "user.email", "sweep-demo@example.invalid")
    git(repo, "add", "--all")
    git(repo, "commit", "-m", "Add sample feature-flag code")
    git(repo, "remote", "add", "origin", GITHUB_REMOTE)
    file_url = "file:///" + bare.as_posix().lstrip("/")
    git(repo, "config", f"url.{file_url}.insteadOf", GITHUB_REMOTE)
    git(repo, "push", "origin", DEMO_BASE_BRANCH)
    return bare, repo


def main() -> int:
    started = time.perf_counter()
    if flagsmith_api_is_reachable():
        print(f"[1/6] Reusing reachable Flagsmith API at {BASE}...")
    else:
        print("[1/6] Starting the local Flagsmith stack...")
        run(["docker", "compose", "up", "-d", "--wait"])
    print("[2/6] Seeding the ten-flag demo project...")
    result = run([sys.executable, "seed/seed.py", "--project", DEMO_PROJECT], capture=True)
    if "Seed complete." not in result.stdout:
        raise RuntimeError("seed script did not report completion")

    client, fs_token = login()
    project_id = project_id_for(client)
    github_get = fix.requests.get
    github_post = fix.requests.post
    retire_get = retire.requests.get
    pr_payloads: list[dict] = []

    with tempfile.TemporaryDirectory(prefix="flagsmith-sweep-demo-") as temp_name:
        parent = Path(temp_name)
        bare, repo = prepare_repo(parent)
        root_string = str(repo.resolve())
        config = ScanConfig(project_id=project_id, repo_root=root_string, min_age_days=0)
        report = scan_project(client, project_id, config)
        plan = build_fix_plan(repo, report)
        print("[3/6] Scanning all ten seeded flags...")
        scan_result = CliRunner().invoke(cli.app, [
            "scan", "--repo", root_string, "--project-id", str(project_id), "--api-url", BASE,
            "--token", fs_token, "--min-age-days", "0",
        ])
        if scan_result.exit_code:
            raise RuntimeError(f"scan failed: {scan_result.output}\n{scan_result.exception!r}")
        print(scan_result.output.strip())

        # The temporary bare repo is the fake GitHub remote; API requests are
        # intercepted so no external repository or project remote is touched.
        def fake_get(url, **kwargs):
            if url == GITHUB_REPOSITORY_API:
                return SimpleNamespace(status_code=200, text="", json=lambda: {"default_branch": DEMO_BASE_BRANCH})
            if "/pulls/1" in url:
                return SimpleNamespace(status_code=200, text="", json=lambda: {
                    "state": "closed", "merged": True, "merged_at": "2026-11-28T12:00:00Z",
                    "body": pr_payloads[0]["body"],
                })
            return SimpleNamespace(status_code=404, text="not mocked", json=lambda: {})

        def fake_post(url, **kwargs):
            pr_payloads.append(kwargs["json"])
            return SimpleNamespace(status_code=201, text="", json=lambda: {"html_url": FAKE_PR_URL})

        fix.requests.get = fake_get
        fix.requests.post = fake_post
        original_fix_git = fix._git

        def demo_fix_git(cwd, *args, **kwargs):
            if args == ("remote", "get-url", "origin"):
                return GITHUB_REMOTE
            return original_fix_git(cwd, *args, **kwargs)

        fix._git = demo_fix_git
        print("[4/6] Running sweep fix --apply against the throwaway local remote...")
        fix_result = CliRunner().invoke(cli.app, [
            "fix", "--repo", root_string, "--project-id", str(project_id), "--api-url", BASE,
            "--token", fs_token, "--min-age-days", "0", "--apply", "--github-token", "local-demo-token",
            "--base", DEMO_BASE_BRANCH, "--branch", DEMO_BRANCH,
        ])
        if fix_result.exit_code:
            raise RuntimeError(fix_result.output)
        if not pr_payloads:
            raise RuntimeError("the fake GitHub PR request was not captured")
        print(fix_result.output.strip())
        print(f"Simulated PR payload captured: {FAKE_PR_URL}")

        branch = DEMO_BRANCH
        decision = input("Review the diff above. Type MERGE to simulate human approval and continue: ")
        if decision.strip() != "MERGE":
            print("Stopped before merge and retire; no Flagsmith flags were deleted.")
            return 1
        git(repo, "switch", DEMO_BASE_BRANCH)
        git(repo, "merge", "--no-ff", branch, "-m", "Human-reviewed Sweep cleanup")
        git(repo, "push", "origin", DEMO_BASE_BRANCH)
        print("[5/6] Simulated a human review and merge of the local cleanup branch.")
        print("[6/6] Retiring only flags changed by the merged cleanup...")
        flags_by_name = {flag.name: flag for flag in report.flags}
        retire.requests.get = fake_get
        for flag_name in sorted(plan.transformed):
            flag = flags_by_name[flag_name]
            retire_result = CliRunner().invoke(cli.app, [
                "retire", "--project-id", str(project_id), "--feature-id", str(flag.id),
                "--pr-url", FAKE_PR_URL, "--api-url", BASE, "--token", fs_token,
                "--github-token", "local-demo-token", "--confirm",
            ])
            if retire_result.exit_code:
                raise RuntimeError(retire_result.output)
            print(retire_result.output.strip())

        fix.requests.get, fix.requests.post, fix._git, retire.requests.get = (
            github_get, github_post, original_fix_git, retire_get
        )

    elapsed = time.perf_counter() - started
    print(f"Demo complete in {elapsed:.1f}s. GitHub was simulated; no external repo was created or pushed.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, RuntimeError, requests.RequestException) as error:
        print(f"demo failed: {error}", file=sys.stderr)
        raise SystemExit(2)
