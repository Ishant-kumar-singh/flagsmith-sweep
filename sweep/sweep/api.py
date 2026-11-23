"""Flagsmith Management API client.

Verified against `Flagsmith/flagsmith@main/openapi.yaml` (see DECISIONS.md).
Base URL defaults to the self-hosted instance from Phase 0.
"""

from __future__ import annotations

import os
from typing import Any

import requests

DEFAULT_BASE = os.environ.get("FLAGSMITH_API_URL", "http://localhost:8000/api/v1/")


class FlagsmithAPIError(RuntimeError):
    pass


class FlagsmithClient:
    def __init__(
        self,
        base_url: str = DEFAULT_BASE,
        master_key: str | None = None,
        token: str | None = None,
        session: requests.Session | None = None,
        timeout: int = 30,
    ):
        self.base_url = base_url.rstrip("/") + "/"
        self.timeout = timeout
        self.session = session or requests.Session()
        if master_key:
            # Management API: Master API Key in the Authorization header.
            self.session.headers["Authorization"] = master_key
        elif token:
            self.session.headers["Authorization"] = f"Token {token}"

    # -- helpers -----------------------------------------------------------
    def _url(self, path: str) -> str:
        return self.base_url + path.lstrip("/")

    def request(self, method: str, path: str, **kw: Any) -> Any:
        try:
            resp = self.session.request(method, self._url(path), timeout=self.timeout, **kw)
        except requests.RequestException as e:
            raise FlagsmithAPIError(f"request failed: {e}") from e
        if resp.status_code >= 400:
            raise FlagsmithAPIError(f"HTTP {resp.status_code} {method} {path}: {resp.text[:300]}")
        if not resp.content:
            return {}
        try:
            return resp.json()
        except ValueError:
            return {}

    def get(self, path: str) -> Any:
        return self.request("GET", path)

    def post(self, path: str, data: dict) -> Any:
        return self.request("POST", path, json=data)

    def patch(self, path: str, data: dict) -> Any:
        return self.request("PATCH", path, json=data)

    def delete(self, path: str) -> Any:
        return self.request("DELETE", path)

    # -- data access -------------------------------------------------------
    def list_projects(self) -> list[dict]:
        data = self.get("projects/")
        return self._results(data)

    def list_environments(self, project_id: int) -> list[dict]:
        return self._results(self.get(f"projects/{project_id}/environments/"))

    def environment_document(self, env_key: str) -> dict:
        """Full per-environment state (`V1EnvironmentDocumentResponse`)."""
        return self.get(f"environments/{env_key}/document/")

    def feature_states(self, env_key: str, feature_id: int | None = None) -> list[dict]:
        path = f"environments/{env_key}/featurestates/"
        if feature_id is not None:
            path += f"?feature={feature_id}"
        return self._results(self.get(path))

    def get_feature(self, project_id: int, feature_id: int) -> dict:
        return self.get(f"projects/{project_id}/features/{feature_id}/")

    def list_segments(self, project_id: int) -> list[dict]:
        return self._results(self.get(f"projects/{project_id}/segments/"))

    def list_tags(self, project_id: int) -> list[dict]:
        return self._results(self.get(f"projects/{project_id}/tags/"))

    def list_experiments(self, env_key: str) -> list[dict]:
        return self._results(self.get(f"environments/{env_key}/experiments/"))

    @staticmethod
    def _results(data: Any) -> list[dict]:
        if isinstance(data, list):
            return data
        if isinstance(data, dict):
            items = data.get("results", [])
            return items if isinstance(items, list) else []
        return []
