# DECISIONS.md — Flagsmith Sweep

Record of what was **verified from primary sources** (the Flagsmith OpenAPI
spec in `Flagsmith/flagsmith@main/openapi.yaml` and the SDK client source)
and the design decisions that follow. Phase 0 artifact.

## 1. Verified API surface (Admin / Management API)

Auth: the Management API authenticates with a **Master API Key** sent in the
`Authorization` header. (OpenAPI `securitySchemes`: `Master API Key`
apiKey-in-header named `Authorization`; also `tokenAuth`.) SDKs use
`X-Environment-Key`.

Confirmed endpoints and response shapes:

| Endpoint | Purpose | Confirmed shape |
|---|---|---|
| `GET /api/v1/projects/` | list projects | `Paginated...List` (results array) |
| `GET /api/v1/projects/{id}/environments/` | environments of a project | list of environment objects (api_key, id, name) |
| `GET /api/v1/environments/{api_key}/document/` | full per-environment state | `V1EnvironmentDocumentResponse` |
| `GET /api/v1/environments/{api_key}/featurestates/` | per-env feature states | `PaginatedFeatureStateSerializerWithIdentityList` |
| `GET /api/v1/projects/{project_pk}/features/{id}/` | one flag's full record | `ListFeature` |
| `GET /api/v1/projects/{project_pk}/segments/` | segments | list of `Segment` |
| `GET /api/v1/environments/{api_key}/experiments/` | experiments | list of `Experiment` |
| `GET /api/v1/projects/{project_pk}/tags/` | tags | list of `Tag` |
| `GET /api/v1/projects/{project_pk}/code-references/` | code refs | available (paid/feature-gated) — we **do not** depend on it |

Key object fields used by the classifier:

* `ListFeature` (one flag): `id`, `name`, `type` (`STANDARD`|`MULTIVARIATE`),
  `default_enabled`, `created_date`, `tags` (array incl. `is_permanent`),
  `multivariate_options`, `num_segment_overrides`, `num_identity_overrides`,
  `is_archived`.
* `FeatureState` (`.../featurestates/` item, or inside the env document):
  `feature` (id/name/type), `enabled`, `feature_state_value`,
  `multivariate_feature_state_values`, `feature_segment`, `experiment`,
  `identity` / `identifier` (when set → identity override).
* `V1EnvironmentDocumentResponse`: `feature_states` + `identity_overrides`.

## 2. Classification rules → verdicts

A flag gets exactly one verdict. Inputs per flag: per-environment feature
states, the `ListFeature` record, and the project's segments/experiments.

* **Permanent-tagged skip** — if any tag has `is_permanent=true`, the flag is
  **SKIPPED** entirely (never touched). (Flagsmith's permanent tags.)
* **Age gate** — if the flag is younger than the configured `--min-age` (days,
  default e.g. 30), it is **UNSURE** (reported, not modified).
* **ON_EVERYWHERE** — all of:
  - type == `STANDARD`,
  - every environment state has `enabled == true`,
  - no `multivariate_feature_state_values` on any state (and `multivariate_options` empty),
  - `num_segment_overrides == 0` and `num_identity_overrides == 0`,
  - not referenced by an active experiment with a known winner (winner only via API result or explicit config).
  → **keep the enabled path** (delete the `else`/guarded branch).
* **OFF_EVERYWHERE** — same conditions but every environment has
  `enabled == false`. → **delete the guarded branch** (keep the else).
* **EXPERIMENT_WINNER** — only when the winning variant is *known*:
  either reported by the API (experiment results) or an explicit winner value
  in `flagsmith-sweep.yaml` (config). The winning path stays; the losing
  variants are removed. If no winner is known → **UNSURE**.
* **UNSURE** — anything else (mixed states, segment/identity overrides,
  multivariate values, experiments without a known winner, age gate). Reported
  with evidence, never modified.

Safety is the core promise: when unsure, do nothing and say why.

## 3. SDK call names to detect (verified from source)

* **JavaScript browser client** (`flagsmith`): `hasFeature(key)` and
  `getValue(key)` on the client instance.
* **Node server client** (`@flagsmith/nodejs`): `flags.isFeatureEnabled(key)`
  and `flags.getFeatureValue(key)` on the `Flags` object.
* **Python client** (`flagsmith`): `flags.is_feature_enabled(key)` and
  `flags.get_feature_value(key)` on the `Flags` object.

The transformer supports constants configurable set of call names (defaults cover
the three above). Supported languages: JavaScript, TypeScript, Python.

## 4. Tech stack (as prescribed, no switch)

* Python 3.12 — the CLI (Typer) and all logic. *Why not another stack:* the
  task is a CLI + GitHub Action + golden-file tests; Python is the lowest-friction
  fit for the py-tree-sitter grammars and the Docker Action, and every judge
  can read it. No reason to switch.
* `py-tree-sitter` with JavaScript / TypeScript / Python grammars for finding
  *and* replacing — never regex (hard rule).
* `pytest` + golden-file tests (input file → expected output file).
* GitHub REST API for branches/commits/PRs (no auto-merge).

## 5. What could not be verified this phase

As of Phase 0 I could **not** call a live instance (this sandbox cannot run
Docker). Pending live verification when the user runs `make up`:

* Exact `Authorization` header format for the Master API Key (token prefix).
* Exact ordering/values of the environment document vs `featurestates` list.
* Whether `GET /projects/{id}/environments/` returns `api_key` fields as the
  document endpoint expects.
* Experiment "results" payload shape (winning variant detection).
* `code_references` availability/authorization on self-hosted community builds.

All of these are exercised by the integration tests wired to the seeded
instance (Phase 2/5) and written defensively so a wrong assumption fails loudly
instead of silently mis-classifying.

## 6. Product decisions

* **Dry-run is the default** everywhere. Any write (commit/PR/delete) requires
  an explicit flag (`--apply`, `--create-pr`, `--delete`).
* **Retire** deletes a flag in Flagsmith only when its cleanup PR has merged,
  behind an explicit `--confirm`/`--delete`.
* Output: `sweep scan` prints a report table; `sweep fix` opens a PR whose body
  lists per-flag verdict, evidence, files changed and a "needs human" list.
* The tool self-hosts for any instance (base URL configurable) — no reliance on
  paid "Stale flags"/Code References features.
