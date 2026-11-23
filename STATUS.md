# STATUS.md

Live status log for the Flagsmith Sweep project. Updated after every phase.

## Phase 0 — research & setup ✅ (committed)

**Done**
- Read the Flagsmith Management API spec (`openapi.yaml` from
  `Flagsmith/flagsmith@main`) and the SDK client source. Verified:
  - Management auth = Master API Key in the `Authorization` header;
    SDKs use `X-Environment-Key`.
  - Endpoints + shapes used by the scanner: `/projects/`, `/projects/{id}/environments/`,
    `/environments/{api_key}/document/` (-> `V1EnvironmentDocumentResponse`),
    `/environments/{key}/featurestates/`, `/projects/{project_pk}/features/{id}/`
    (-> `ListFeature`), `/projects/{project_pk}/segments/`, `/tags/`,
    `/environments/{key}/experiments/`.
  - `ListFeature` gives `type`, `tags[].is_permanent`, `multivariate_options`,
    `num_segment_overrides`, `num_identity_overrides`, `created_date` — enough to
    classify without enumerating identities.
  - `Experiment` exposes a `winner` field (for EXPERIMENT_WINNER).
  - SDK call names confirmed from source: JS browser `hasFeature`/`getValue`;
    Node server `isFeatureEnabled`/`getFeatureValue`; Python
    `is_feature_enabled`/`get_feature_value`.
- Wrote `DECISIONS.md` (the full record).
- Scaffolded repo: `docker-compose.yml` (official self-hosted stack), `env.example`,
  `seed/seed.py`, `Makefile`, `.gitignore`.

**Could not verify this phase** (no Docker in this sandbox)
- Live API responses (the seeded instance). Endpoints/shapes are from the spec +
  source, not from a running server.
- The bootstrap endpoints (`POST /auth/users/`, `/auth/login/`, `/organisations/`,
  `/projects/`) are NOT in the vendored OpenAPI spec; the seed uses them best-effort.
- Exact `Authorization` header token prefix and environment-document ordering.
- Experiment "results" payload (winner detection) vs the `winner` field.
- `code_references` availability on community builds (we don't depend on it).

---
