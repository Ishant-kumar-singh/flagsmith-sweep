"""Post-merge flag retirement guarded by a confirmed merged cleanup PR."""

from __future__ import annotations

import re
from urllib.parse import urlparse

import requests

from .api import FlagsmithAPIError, FlagsmithClient


SWEEP_PR_HEADING = "## Flagsmith Sweep cleanup"


def _parse_pr_url(pr_url: str) -> tuple[str, int]:
    parsed = urlparse(pr_url)
    match = re.fullmatch(r"/([^/]+)/([^/]+)/pull/(\d+)/?", parsed.path)
    if parsed.scheme != "https" or parsed.hostname != "github.com" or match is None:
        raise RuntimeError("--pr-url must be a GitHub pull request URL like https://github.com/owner/repo/pull/123")
    owner, repo, number = match.groups()
    return f"{owner}/{repo}", int(number)


def _get_merged_cleanup_pr(pr_url: str, flag_name: str, token: str) -> dict:
    if not token:
        raise RuntimeError("GitHub token is required (set GITHUB_TOKEN or pass --github-token)")
    slug, number = _parse_pr_url(pr_url)
    try:
        response = requests.get(
            f"https://api.github.com/repos/{slug}/pulls/{number}",
            headers={
                "Accept": "application/vnd.github+json",
                "Authorization": f"Bearer {token}",
                "X-GitHub-Api-Version": "2022-11-28",
            },
            timeout=30,
        )
    except requests.RequestException as exc:
        raise RuntimeError(f"GitHub PR lookup failed: {exc}") from exc
    if response.status_code >= 400:
        raise RuntimeError(f"GitHub PR lookup failed ({response.status_code}): {response.text[:300]}")
    pr = response.json()
    body = pr.get("body") or ""
    if pr.get("state") != "closed" or pr.get("merged") is not True or not pr.get("merged_at"):
        raise RuntimeError("cleanup PR is not merged; the Flagsmith flag was not deleted")
    if SWEEP_PR_HEADING not in body:
        raise RuntimeError("PR is not marked as a Flagsmith Sweep cleanup; the flag was not deleted")
    escaped_name = re.escape(flag_name)
    if not re.search(rf"\*\*{escaped_name}\s+—\s+[A-Z_]+\*\*", body):
        raise RuntimeError(f"merged PR body does not list flag {flag_name!r}; the flag was not deleted")
    return pr


def retire_feature(
    client: FlagsmithClient,
    *,
    project_id: int,
    feature_id: int,
    pr_url: str,
    github_token: str,
    confirmed: bool,
) -> str:
    """Delete a feature only after explicit confirmation and a matching merged PR."""
    if not confirmed:
        raise RuntimeError("refusing to retire a flag without --confirm; nothing was deleted")
    try:
        feature = client.get_feature(project_id, feature_id)
    except FlagsmithAPIError as exc:
        raise RuntimeError(f"could not load Flagsmith feature {feature_id}: {exc}") from exc
    if not feature or feature.get("id") != feature_id or not feature.get("name"):
        raise RuntimeError(f"Flagsmith feature {feature_id} was not found or has no name")

    _get_merged_cleanup_pr(pr_url, feature["name"], github_token)
    try:
        client.delete(f"projects/{project_id}/features/{feature_id}/")
    except FlagsmithAPIError as exc:
        name = feature["name"]
        raise RuntimeError(f"could not delete Flagsmith feature {name!r}: {exc}") from exc
    return feature["name"]
