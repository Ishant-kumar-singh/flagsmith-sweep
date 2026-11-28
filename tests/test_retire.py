"""Safety tests for post-merge Flagsmith flag deletion."""

from __future__ import annotations

import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, "sweep")

from sweep import retire


class FakeFlagsmith:
    def __init__(self):
        self.deleted: list[str] = []

    def get_feature(self, project_id, feature_id):
        assert project_id == 7
        assert feature_id == 42
        return {"id": 42, "name": "legacy_banner"}

    def delete(self, path):
        self.deleted.append(path)


def gh_response(*, merged=True, body=None):
    return SimpleNamespace(
        status_code=200,
        text="",
        json=lambda: {
            "state": "closed" if merged else "open",
            "merged": merged,
            "merged_at": "2026-11-28T12:00:00Z" if merged else None,
            "body": body if body is not None else (
                "## Flagsmith Sweep cleanup\n\n"
                "- **legacy_banner — OFF_EVERYWHERE**: disabled in every environment\n"
            ),
        },
    )


def test_retire_refuses_without_explicit_confirmation(monkeypatch):
    client = FakeFlagsmith()
    monkeypatch.setattr(retire.requests, "get", lambda *_args, **_kwargs: pytest.fail("PR lookup should not run"))
    with pytest.raises(RuntimeError, match="without --confirm"):
        retire.retire_feature(
            client, project_id=7, feature_id=42, pr_url="https://github.com/acme/app/pull/9",
            github_token="test", confirmed=False,
        )
    assert client.deleted == []


def test_retire_refuses_unmerged_pr(monkeypatch):
    client = FakeFlagsmith()
    monkeypatch.setattr(retire.requests, "get", lambda *_args, **_kwargs: gh_response(merged=False))
    with pytest.raises(RuntimeError, match="not merged"):
        retire.retire_feature(
            client, project_id=7, feature_id=42, pr_url="https://github.com/acme/app/pull/9",
            github_token="test", confirmed=True,
        )
    assert client.deleted == []


def test_retire_refuses_merged_pr_for_another_flag(monkeypatch):
    client = FakeFlagsmith()
    body = "## Flagsmith Sweep cleanup\n- **different_flag — OFF_EVERYWHERE**: evidence\n"
    monkeypatch.setattr(retire.requests, "get", lambda *_args, **_kwargs: gh_response(body=body))
    with pytest.raises(RuntimeError, match="does not list flag"):
        retire.retire_feature(
            client, project_id=7, feature_id=42, pr_url="https://github.com/acme/app/pull/9",
            github_token="test", confirmed=True,
        )
    assert client.deleted == []


def test_retire_deletes_only_matching_merged_cleanup_pr(monkeypatch):
    client = FakeFlagsmith()
    requests_seen = []

    def get(url, **kwargs):
        requests_seen.append((url, kwargs))
        return gh_response()

    monkeypatch.setattr(retire.requests, "get", get)
    name = retire.retire_feature(
        client, project_id=7, feature_id=42, pr_url="https://github.com/acme/app/pull/9",
        github_token="test-token", confirmed=True,
    )
    assert name == "legacy_banner"
    assert client.deleted == ["projects/7/features/42/"]
    assert requests_seen[0][0] == "https://api.github.com/repos/acme/app/pulls/9"
    assert requests_seen[0][1]["headers"]["Authorization"] == "Bearer test-token"
