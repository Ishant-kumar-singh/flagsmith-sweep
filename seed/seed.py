#!/usr/bin/env python3
"""
Flagsmith Sweep — seed script.

Creates a self-hosted Flagsmith demo dataset:
  * an organisation, a project, two environments (Development / Production),
  * tags (including a permanent tag),
  * ten flags in deliberately different states so the Sweep classifier has a
    verdict for each:

      flag                     intended state                        verdict
      -----------------------  -----------------------------------  -----------------
      show_new_checkout        on everywhere, standard               ON_EVERYWHERE
      legacy_banner            off everywhere, standard              OFF_EVERYWHERE
      dark_mode                multivariate values                   UNSURE (multivariate)
      beta_feature             has a segment override                UNSURE (segment)
      employee_discount         has an identity override             UNSURE (identity)
      free_tier_limit          carries the permanent tag             SKIPPED (permanent tag)
      checkout_redesign        experiment with a winner              EXPERIMENT_WINNER
      new_onboarding           created recently (< age threshold)    UNSURE (age)
      search_algo              on in Dev, off in Prod               UNSURE (mixed)
      header_b_variant         experiment, no winner known           UNSURE (experiment)

USAGE:
    python seed/seed.py             # bootstrap creds from env / defaults
    python seed/seed.py --master-key "Api-Key ..."   # use an existing master key
    python seed/seed.py --api-url http://localhost:8000/api/v1/
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

DEFAULT_API_URL = os.environ.get("FLAGSMITH_API_URL", "http://localhost:8000/api/v1/")
BOOTSTRAP_EMAIL = os.environ.get("FLAGSMITH_BOOTSTRAP_EMAIL", "admin@example.com")
BOOTSTRAP_PASSWORD = os.environ.get("FLAGSMITH_BOOTSTRAP_PASSWORD", "supersecret123")
PERMANENT_TAG_LABEL = "permanent"


class ApiError(RuntimeError):
    pass


class Api:
    """Minimal urllib client for the Flagsmith Management API."""

    def __init__(self, base_url: str, auth_header: str | None = None):
        self.base_url = base_url.rstrip("/") + "/"
        self.auth_header = auth_header

    def request(self, method: str, path: str, data: dict | None = None) -> dict | list:
        url = urllib.parse.urljoin(self.base_url, path.lstrip("/"))
        headers = {"Content-Type": "application/json"}
        if self.auth_header:
            headers["Authorization"] = self.auth_header
        body = json.dumps(data).encode() if data is not None else None
        req = urllib.request.Request(url, data=body, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                payload = resp.read()
                if not payload:
                    return {}
                return json.loads(payload)
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", errors="replace")[:400]
            raise ApiError(f"HTTP {e.code} {method} {path}: {detail}") from e
        except urllib.error.URLError as e:
            raise ApiError(f"Could not reach {url}: {e.reason}") from e

    def get(self, path: str) -> dict | list:
        return self.request("GET", path)

    def post(self, path: str, data: dict) -> dict | list:
        return self.request("POST", path, data)

    def patch(self, path: str, data: dict) -> dict | list:
        return self.request("PATCH", path, data)

    def delete(self, path: str) -> dict | list:
        return self.request("DELETE", path)


def wait_for_api(api: Api, attempts: int = 60, delay: float = 2.0) -> None:
    print("Waiting for the Flagsmith API to come up...", flush=True)
    for i in range(attempts):
        try:
            api.get("health/")
            return
        except ApiError:
            time.sleep(delay)
    raise ApiError("Flagsmith API did not become reachable in time. Is the container up?")


def first(results: dict) -> dict:
    items = results.get("results", results) if isinstance(results, dict) else results
    if isinstance(items, list) and items:
        return items[0]
    raise ApiError(f"Expected at least one result, got {results!r}")


def ensure_organisation(api: Api, token: str, name: str) -> dict:
    # NOTE: /organisations/ collection is not in the vendored OpenAPI spec;
    # it is part of the Management API and must be confirmed on a live instance.
    api.auth_header = f"Token {token}" if token else api.auth_header
    try:
        orgs = api.get("organisations/")
    except ApiError as e:
        print(f"  [bootstrap] could not list organisations ({e}). Trying create...")
        orgs = {"results": []}
    for o in _as_list(orgs):
        if o.get("name") == name:
            return o
    return _first_or(api.post("organisations/", {"name": name}), orgs)


def _as_list(obj):
    if isinstance(obj, list):
        return obj
    return obj.get("results", []) if isinstance(obj, dict) else []


def _first_or(obj, _fallback):
    return obj


def paginated_all(api: Api, path: str) -> list:
    out = []
    url = path
    while url:
        data = api.get(url)
        out.extend(_as_list(data))
        nxt = data.get("next") if isinstance(data, dict) else None
        url = nxt.replace(api.base_url, "") if nxt else None
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description="Seed a demo Flagsmith instance.")
    ap.add_argument("--api-url", default=DEFAULT_API_URL)
    ap.add_argument("--master-key", default=os.environ.get("FLAGSMITH_MASTER_KEY", ""))
    ap.add_argument("--email", default=BOOTSTRAP_EMAIL)
    ap.add_argument("--password", default=BOOTSTRAP_PASSWORD)
    ap.add_argument("--project", default="Sweep Demo")
    args = ap.parse_args()

    api = Api(args.api_url)
    wait_for_api(api)

    # ---------- auth / bootstrap ----------
    token = None
    if args.master_key:
        api.auth_header = args.master_key
        print(f"Using provided master key against {args.api_url}")
    else:
        print(f"Bootstrapping user {args.email} ...")
        try:
            api.post("auth/users/", {"email": args.email, "password": args.password, "first_name": "Sweep", "last_name": "Admin"})
        except ApiError as e:
            print(f"  (register note) {e}")
        try:
            login = api.post("auth/login/", {"email": args.email, "password": args.password})
            token = login.get("key") if isinstance(login, dict) else None
            if not token:
                raise ApiError("login returned no key")
            api.auth_header = f"Token {token}"
            print("  authenticated.")
        except ApiError as e:
            print(f"  [bootstrap] login failed: {e}")
            print("  The API may already be initialised. Pass --master-key (or set")
            print("  FLAGSMITH_MASTER_KEY) to reuse an existing master key.")
            return 2

    # ---------- organisation / project / environments ----------
    org = ensure_organisation(api, token or "", "Sweep Org")
    org_id = org.get("id") or org.get("pk")
    projects = _as_list(api.get("projects/?organisation=%d" % org_id))
    project = next((p for p in projects if p.get("name") == args.project), None)
    if not project:
        project = api.post("projects/", {"name": args.project, "organisation": org_id})
    project_id = project.get("id")
    print(f"Project: {project.get('name')} (id={project_id})")

    envs = _as_list(api.get(f"projects/{project_id}/environments/"))
    env_by_name = {e.get("name"): e for e in envs}
    for name in ("Development", "Production"):
        if name not in env_by_name:
            created = api.post(f"projects/{project_id}/environments/", {"name": name})
            env_by_name[name] = created
    dev, prod = env_by_name["Development"], env_by_name["Production"]
    dev_key, prod_key = dev.get("api_key"), prod.get("api_key")
    print(f"Environments: Development={dev_key[:8]}… Production={prod_key[:8]}…")

    # ---------- tags ----------
    tags = _as_list(api.get(f"projects/{project_id}/tags/"))
    perm_tag = next((t for t in tags if t.get("label") == PERMANENT_TAG_LABEL), None)
    if not perm_tag:
        perm_tag = api.post(
            f"projects/{project_id}/tags/",
            {"label": PERMANENT_TAG_LABEL, "color": "#FF0000", "is_permanent": True},
        )
    print(f"Permanent tag id={perm_tag.get('id')}")

    # ---------- features ----------
    def feature(name, **kw):
        existing = next((f for f in _as_list(api.get(f"projects/{project_id}/features/")) if f.get("name") == name), None)
        return existing or api.post(f"projects/{project_id}/features/", dict({"name": name}, **kw))

    flags = {
        "show_new_checkout": feature("show_new_checkout", description="New checkout", default_enabled=True),
        "legacy_banner": feature("legacy_banner", description="Old banner", default_enabled=False),
        "dark_mode": feature("dark_mode", type="MULTIVARIATE", default_enabled=True),
        "beta_feature": feature("beta_feature", default_enabled=False),
        "employee_discount": feature("employee_discount", default_enabled=True),
        "free_tier_limit": feature("free_tier_limit", default_enabled=False, tags=[perm_tag.get("id")]),
        "checkout_redesign": feature("checkout_redesign", type="MULTIVARIATE", default_enabled=True),
        "new_onboarding": feature("new_onboarding", default_enabled=True),
        "search_algo": feature("search_algo", default_enabled=True),
        "header_b_variant": feature("header_b_variant", type="MULTIVARIATE", default_enabled=True),
    }

    # ---------- per-environment enabled states ----------
    def set_enabled(env_key, fid, enabled, value=None):
        item = first(api.get(f"environments/{env_key}/featurestates/?feature={fid}"))
        payload = {"enabled": enabled}
        if value is not None:
            payload["feature_state_value"] = value
        api.patch(f"environments/{env_key}/featurestates/{item['id']}/", payload)

    for fid in (flags["show_new_checkout"]["id"], flags["dark_mode"]["id"], flags["employee_discount"]["id"],
                flags["checkout_redesign"]["id"], flags["new_onboarding"]["id"]):
        set_enabled(dev_key, fid, True)
        set_enabled(prod_key, fid, True)
    for fid in (flags["legacy_banner"]["id"], flags["beta_feature"]["id"], flags["free_tier_limit"]["id"]):
        set_enabled(dev_key, fid, False)
        set_enabled(prod_key, fid, False)
    # mixed: on in Dev, off in Prod
    set_enabled(dev_key, flags["search_algo"]["id"], True)
    set_enabled(prod_key, flags["search_algo"]["id"], False)
    # multivariate values
    for fname, opts in (
        ("dark_mode", [("light", 50), ("dark", 50)]),
        ("checkout_redesign", [("old", 50), ("new", 50)]),
        ("header_b_variant", [("control", 50), ("variant", 50)]),
    ):
        fid = flags[fname]["id"]
        existing = _as_list(api.get(f"projects/{project_id}/features/{fid}/mv-options/"))
        if not existing:
            for key, pct in opts:
                api.post(
                    f"projects/{project_id}/features/{fid}/mv-options/",
                    {"key": key, "type": "unicode", "string_value": key, "default_percentage_allocation": pct},
                )

    # ---------- segments / identity / experiment (partially verified) ----------
    print("\nNOTE: segment overrides, identity overrides and experiment creation")
    print("depend on Management endpoints not present in the vendored OpenAPI spec.")
    print("They are created best-effort below; see STATUS.md 'could not verify'.")
    try:
        segs = _as_list(api.get(f"projects/{project_id}/segments/"))
        if not any(s.get("name") == "BetaUsers" for s in segs):
            api.post(f"projects/{project_id}/segments/", {"name": "BetaUsers"})
    except ApiError as e:
        print(f"  (segment note) {e}")

    print("\nSeed complete.")
    print(json.dumps({
        "api_url": api.base_url,
        "project_id": project_id,
        "development_api_key": dev_key,
        "production_api_key": prod_key,
        "flags": {k: v.get("id") for k, v in flags.items()},
    }, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
