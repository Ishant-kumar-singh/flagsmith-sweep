"""Docker action adapter for the existing Sweep CLI."""

from __future__ import annotations

import os
import sys

from typer.testing import CliRunner

from sweep.cli import app


def main() -> int:
    command = os.environ.get("INPUT_COMMAND", "scan").strip().lower()
    if command not in {"scan", "fix"}:
        print("INPUT_COMMAND must be 'scan' or 'fix'.", file=sys.stderr)
        return 2

    api_url = os.environ.get("INPUT_API_URL", "https://edge.api.flagsmith.com/api/v1/")
    master_key = os.environ.get("INPUT_MASTER_KEY", "")
    project_id = os.environ.get("INPUT_PROJECT_ID", "").strip()
    min_age_days = os.environ.get("INPUT_MIN_AGE_DAYS", "30")
    github_token = os.environ.get("INPUT_GITHUB_TOKEN", "")
    apply = os.environ.get("INPUT_APPLY", "false").strip().lower() == "true"
    repo = os.environ.get("GITHUB_WORKSPACE", ".")

    if not master_key:
        print("master_key input is required.", file=sys.stderr)
        return 2
    if apply and command != "fix":
        print("apply=true is only valid with command=fix.", file=sys.stderr)
        return 2

    args = [command, "--repo", repo, "--api-url", api_url, "--master-key", master_key,
            "--min-age-days", min_age_days]
    if project_id:
        args.extend(["--project-id", project_id])
    if command == "fix":
        if github_token:
            args.extend(["--github-token", github_token])
        if apply:
            args.append("--apply")

    result = CliRunner().invoke(app, args)
    if result.output:
        print(result.output, end="")
    if result.exception is not None:
        print(f"Sweep failed: {result.exception}", file=sys.stderr)
    return result.exit_code


if __name__ == "__main__":
    raise SystemExit(main())
