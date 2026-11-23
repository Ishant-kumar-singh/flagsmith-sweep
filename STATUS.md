# STATUS.md

Live status log for the Flagsmith Sweep project. Updated after every phase.

## Phase 1 — vertical slice ✅ (committed)
Core package + rewriter; 10 passing tests.

## Phase 2 — scanner ✅ (committed, then live-validated)

**Done**
- `repo.py` tree-sitter walker, `scan.py` orchestrator, `sweep scan` CLI.
- Classification rules implemented (safety-first ordering).

**Live validation (run against the real self-hosted instance)**
- Fixed `seed/seed.py` against the actual Management API:
  - Environment creation is `POST /environments/` with `{name, project}`
    (NOT `/projects/{id}/environments/`).
  - Multivariate-option creation requires a `feature` field.
  - `control` is a **reserved** variant key (renamed header variants).
  - Segment override: `POST /environments/{key}/features/{fid}/create-segment-override/`
    with `{feature_segment:{segment:id}, enabled, feature_state_value:{...}}`.
  - Identity override: `POST /environments/{key}/identities/` then
    `POST /environments/{key}/identities/{iid}/featurestates/`.
- Corrected the scanner to use *verified* override sources:
  - Identity overrides come from the environment document's `identity_overrides[].identity_features`.
  - Segment overrides come from `GET /projects/{pid}/segments/{sid}/associated-features/`
    (the `num_segment_overrides`/`num_identity_overrides` feature fields are *not*
    populated in community builds).
- Verified all 10 seeded flags classify correctly (`scripts/verify_live.py`):
  ON/EVERYWHERE (show_new_checkout, new_onboarding), OFF_EVERYWHERE
  (legacy_banner), UNSURE-multivariate (dark_mode, checkout_redesign,
  header_b_variant), UNSURE-segment (beta_feature), UNSURE-identity
  (employee_discount), UNSURE-mixed (search_algo), SKIPPED-permanent
  (free_tier_limit).
- Age gate works as designed: fresh flags are UNSURE until `--min-age-days`
  passes (demo uses `--min-age-days 0`).

**Verified**: `pytest tests/` → 21 passed; `scripts/verify_live.py` → correct verdicts.

**Could not verify**
- Real experiments/winner variants were not created (complex); EXPERIMENT_WINNER
  is exercised via the explicit-winner config path instead.
- `probe_flag` is leftover test data in my dev instance (not created by seed.py).

---
