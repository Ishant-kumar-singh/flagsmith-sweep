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
      checkout_redesign        multivariate, no known winner        UNSURE (experiment/mv)
      new_onboarding           created recently (< age threshold)    UNSURE (age)
      search_algo              on in Dev, off in Prod               UNSURE (mixed)
      header_b_variant         multivariate, no known winner        UNSURE (experiment/mv)

Endpoints verified against the live self-hosted instance (Nov 2026):
  * POST /auth/login/ {email,password} -> {key}          (bootstrap)
  * POST /environments/ {name,project} -> env            (create environment)
  * POST /projects/{pid}/features/ {name,...} -> feature
  * POST /projects/{pid}/tags/ {label,color,is_permanent} -> tag
  * POST /projects/{pid}/features/{fid}/mv-options/      {feature,key,type,string_value,default_percentage_allocation}
  * POST /projects/{pid}/segments/ {name,rules:[{type:ALL,rules:[],conditions:[]}]}
  * POST /environments/{key}/features/{fid}/create-segment-override/
        {feature_segment:{segment:id},enabled,feature_state_value:{type:"unicode",string_value}}
  * POST /environments/{key}/identities/ {identifier}
  * POST /environments/{key}/identities/{iid}/featurestates/ {feature,enabled}
  * PATCH /environments/{key}/featurestates/{id}/ {enabled}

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
# Throwaway bootstrap credentials for a local disposable Flagsmith demo stack only.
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
                try:
                    return json.loads(payload)
                except (json.JSONDecodeError, UnicodeDecodeError):
                    return {"_raw": payload.decode("utf-8", errors="replace")[:500]}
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


def wait_for_api(api: Api, attempts: int = 60, delay: float = 2.0) -> None:
    print("Waiting for the Flagsmith API to come up...", flush=True)
    probe_url = urllib.parse.urljoin(api.base_url, "projects/")
    for _ in range(attempts):
        try:
            req = urllib.request.Request(probe_url, method="GET", headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=10):
                return
        except urllib.error.HTTPError:
            return
        except urllib.error.URLError:
            time.sleep(delay)
    raise ApiError("Flagsmith API did not become reachable in time. Is the container up?")


def as_list(obj):
    if isinstance(obj, list):
        return obj
    if isinstance(obj, dict):
        res = obj.get("results", [])
        return res if isinstance(res, list) else []
    return []


def ensure_organisation(api: Api, name: str) -> dict:
    try:
        orgs = as_list(api.get("organisations/"))
        for o in orgs:
            if o.get("name") == name:
                return o
    except ApiError:
        pass
    return api.post("organisations/", {"name": name})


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

    if args.master_key:
        api.auth_header = args.master_key
        print(f"Using provided master key against {args.api_url}")
        token = None
    else:
        print(f"Bootstrapping user {args.email} ...")
        try:
            api.post("auth/users/", {"email": args.email, "password": args.password,
                                     "first_name": "Sweep", "last_name": "Admin"})
        except ApiError as e:
            print(f"  (register note) {e}")
        login = api.post("auth/login/", {"email": args.email, "password": args.password})
        token = login.get("key") if isinstance(login, dict) else None
        if not token:
            print("  login returned no key; pass --master-key to reuse an existing master key.")
            return 2
        api.auth_header = f"Token {token}"
        print("  authenticated.")

    # ---------- organisation / project ----------
    org = ensure_organisation(api, "Sweep Org")
    org_id = org.get("id") or org.get("pk")
    projects = as_list(api.get("projects/"))
    project = next((p for p in projects if p.get("name") == args.project), None)
    if not project:
        project = api.post("projects/", {"name": args.project, "organisation": org_id})
    project_id = project.get("id")
    print(f"Project: {project.get('name')} (id={project_id})")

    # ---------- environments (top-level /environments/ endpoint) ----------
    envs = as_list(api.get(f"projects/{project_id}/environments/"))
    env_by_name = {e.get("name"): e for e in envs}
    for name in ("Development", "Production"):
        if name not in env_by_name:
            created = api.post("environments/", {"name": name, "project": project_id})
            env_by_name[name] = created
    dev, prod = env_by_name["Development"], env_by_name["Production"]
    dev_key, prod_key = dev.get("api_key"), prod.get("api_key")
    print(f"Environments: Development={dev_key[:8]}… Production={prod_key[:8]}…")

    # ---------- tags ----------
    tags = as_list(api.get(f"projects/{project_id}/tags/"))
    perm_tag = next((t for t in tags if t.get("label") == PERMANENT_TAG_LABEL), None)
    if not perm_tag:
        perm_tag = api.post(
            f"projects/{project_id}/tags/",
            {"label": PERMANENT_TAG_LABEL, "color": "#FF0000", "is_permanent": True},
        )
    print(f"Permanent tag id={perm_tag.get('id')}")

    # ---------- features ----------
    existing_features = as_list(api.get(f"projects/{project_id}/features/"))

    def feature(name, **kw):
        found = next((f for f in existing_features if f.get("name") == name), None)
        if found:
            return found
        payload = {"name": name, **kw}
        return api.post(f"projects/{project_id}/features/", payload)

    flags = {
        "show_new_checkout": feature("show_new_checkout", description="New checkout", default_enabled=True),
        "legacy_banner": feature("legacy_banner", description="Old banner", default_enabled=False),
        "dark_mode": feature("dark_mode", type="MULTIVARIATE", default_enabled=True),
        "beta_feature": feature("beta_feature", default_enabled=False),
        "employee_discount": feature("employee_discount", default_enabled=True),
        "free_tier_limit": feature("free_tier_limit", default_enabled=False,
                                     tags=[perm_tag.get("id")]),
        "checkout_redesign": feature("checkout_redesign", type="MULTIVARIATE", default_enabled=True),
        "new_onboarding": feature("new_onboarding", default_enabled=True),
        "search_algo": feature("search_algo", default_enabled=True),
        "header_b_variant": feature("header_b_variant", type="MULTIVARIATE", default_enabled=True),
    }

    # ---------- per-environment enabled states ----------
    def set_enabled(env_key, fid, enabled):
        item = as_list(api.get(f"environments/{env_key}/featurestates/?feature={fid}"))[0]
        api.patch(f"environments/{env_key}/featurestates/{item['id']}/", {"enabled": enabled})

    for fid in (
        flags["show_new_checkout"]["id"], flags["dark_mode"]["id"], flags["employee_discount"]["id"],
        flags["checkout_redesign"]["id"], flags["new_onboarding"]["id"],
    ):
        set_enabled(dev_key, fid, True)
        set_enabled(prod_key, fid, True)
    for fid in (flags["legacy_banner"]["id"], flags["beta_feature"]["id"], flags["free_tier_limit"]["id"]):
        set_enabled(dev_key, fid, False)
        set_enabled(prod_key, fid, False)
    set_enabled(dev_key, flags["search_algo"]["id"], True)
    set_enabled(prod_key, flags["search_algo"]["id"], False)

    # ---------- multivariate options ----------
    for fname, opts in (
        ("dark_mode", [("light", 50), ("dark", 50)]),
        ("checkout_redesign", [("old", 50), ("new", 50)]),
        ("header_b_variant", [("variant_a", 50), ("variant_b", 50)]),
    ):
        fid = flags[fname]["id"]
        existing = as_list(api.get(f"projects/{project_id}/features/{fid}/mv-options/"))
        if not existing:
            for key, pct in opts:
                api.post(
                    f"projects/{project_id}/features/{fid}/mv-options/",
                    {"feature": fid, "key": key, "type": "unicode",
                     "string_value": key, "default_percentage_allocation": pct},
                )

    # ---------- segment + segment override for beta_feature ----------
    segs = as_list(api.get(f"projects/{project_id}/segments/"))
    seg = next((s for s in segs if s.get("name") == "BetaUsers"), None)
    if not seg:
        seg = api.post(f"projects/{project_id}/segments/",
                       {"name": "BetaUsers", "rules": [{"type": "ALL", "rules": [], "conditions": []}]})
    seg_id = seg.get("id")
    try:
        api.post(
            f"environments/{dev_key}/features/{flags['beta_feature']['id']}/create-segment-override/",
            {"feature_segment": {"segment": seg_id}, "enabled": False,
             "feature_state_value": {"type": "unicode", "string_value": "off"}},
        )
        print(f"  segment override: beta_feature -> segment {seg_id}")
    except ApiError as e:
        print(f"  (segment override note) {e}")

    # ---------- identity override for employee_discount ----------
    identities = as_list(api.get(f"environments/{dev_key}/identities/?identifier=employee-123"))
    ident = next((item for item in identities if item.get("identifier") == "employee-123"), None)
    if not ident:
        ident = api.post(f"environments/{dev_key}/identities/", {"identifier": "employee-123"})
    iid = ident.get("id")
    document = api.get(f"environments/{dev_key}/document/")
    identity = next(
        (item for item in document.get("identity_overrides") or [] if item.get("identifier") == "employee-123"),
        {},
    )
    identity_feature_ids = {
        (state.get("feature") or {}).get("id") for state in identity.get("identity_features") or []
    }
    if flags["employee_discount"]["id"] not in identity_feature_ids:
        api.post(
            f"environments/{dev_key}/identities/{iid}/featurestates/",
            {"feature": flags["employee_discount"]["id"], "enabled": False},
        )
        print(f"  identity override: employee_discount -> identity {iid}")
    else:
        print(f"  identity override already exists for employee_discount -> identity {iid}")

    print("\nSeed complete.")
    print(json.dumps({
        "api_url": api.base_url,
        "project_id": project_id,
        "development_api_key": dev_key,
        "production_api_key": prod_key,
        "flags": {k: v.get("id") for k, v in flags.items()},
        "permanent_tag_id": perm_tag.get("id"),
        "segment_id": seg_id,
    }, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
