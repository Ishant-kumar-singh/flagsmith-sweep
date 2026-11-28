# STATUS.md

Live status log for the Flagsmith Sweep project. Updated after every phase.

## Final stretch — Step 1: scan output polish ✅

- Terminal output now uses a Rich table with verdict, flag, usage count, and reason; verdicts are color-coded. Non-terminal output retains the previous plain-text format.
- Added Rich as a direct dependency and a golden CLI test for captured plain-text output.
- **Works:** `tests/test_cli.py` → 1 passed; full suite → 28 passed when run with process access for the Git-backed integration test.
- **Could not verify:** Full suite in the default sandbox still hits the Windows Git/MSYS named-object permission error in the existing Git-backed test. Step 4 will remove that test's dependence on special process permissions.

## Final stretch — Step 2: manual GitHub runbook ✅

- Added `REAL_RUN.md` with PowerShell commands for the user to create a disposable private repository, push only the sample app, create a one-day fine-grained PAT limited to that repository with Contents and Pull requests read/write, set it for one session, run `sweep fix --apply`, review/merge, retire the three rewritten flags, verify removal, and revoke the token.
- Included expected output at each stage and a warning that this repository's Compose stack has no Flagsmith dashboard. The runbook gives an API verification fallback.
- **Works:** runbook commands and expected states were reviewed against the current CLI, sample files, seed script, and retire guard.
- **Could not verify:** No repository was created or pushed, no token was created/handled, and no real PR was run; these are intentionally manual steps for the user.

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

## Phase 4 — `sweep fix` ✅ (implementation complete)

- Added a read-only rewrite plan by default; it prints a unified diff and never
  writes source files unless `--apply` is supplied.
- `sweep fix --apply` requires a clean working tree, creates a fresh branch from
  the GitHub default branch (or `--base`), commits only planned source files,
  pushes the branch, and opens a PR through the GitHub REST API.
- PR body includes verdicts, evidence, changed files, and a needs-human list.
- Experiment winner usages remain untouched until a variant-aware rewriter is
  available; they are called out for human review.
- GitHub token comes from `GITHUB_TOKEN` or `--github-token`; branch can be
  overridden with `--branch`.
- The GitHub token is supplied to Git over an HTTPS authorization header via the child-process environment, not command arguments.
- Full suite after Phase 4: `pytest tests/ -q` → 23 passed (22 existing plus the isolated fix integration test).
- Isolated fake-repository exercise: `sweep fix --apply` created the cleanup branch and commit, pushed to a local bare remote, and sent a PR body containing verdicts, evidence, changed files, and needs-human details.
- **Could not verify:** A live GitHub push/PR; browser is signed out and no GitHub token was available. No push was made to the project repository.

## Phase 5 — `sweep retire` ✅ (implementation complete)

- Added `sweep retire --project-id --feature-id --pr-url`; it requires `--confirm`, checks GitHub that the PR is closed and merged, and verifies the Sweep PR body names the target feature before deleting it.
- Added safety tests for missing confirmation, unmerged PRs, wrong-flag PRs, and a successful matched merged PR.
- Live Flagsmith check: created a uniquely named disposable feature, invoked `sweep retire --confirm` with a stubbed merged Sweep PR response, and verified the feature endpoint returned 404 afterward. All ten seeded flags remained untouched.
- Full suite: `pytest tests/ -q` → 27 passed.
- **Could not verify:** GitHub's live merged-PR API response; this check used a stub because no GitHub token was available.

## Phase 7 — local demo ✅ (simulated GitHub path)

- Added realistic JavaScript and Python sample code covering all ten seeded flag names.
- Added `make demo` → `scripts/demo.py`: starts Docker, seeds, scans, runs `sweep fix --apply` against a disposable local bare remote, pauses for a typed `MERGE`, merges locally, then retires only rewritten flags with a mocked merged-PR response.
- Made identity seeding idempotent; verified rerunning the seed script does not add duplicate `employee-123` identities.
- Demo completed twice against the local Flagsmith instance in 20.6s and 20.2s. Each run showed exactly ten flags and retired only the three rewritten flags; the ten-flag dataset was reseeded between runs.
- Fixed the scan CLI's unsupported `dim` color (`SKIPPED` now renders as `bright_black`) and deduplicated needs-human notes per flag/file. Added a CLI regression test and coverage for duplicate usages.
- Full suite: `pytest tests/ -q` → 28 passed.
- **Could not verify:** The GitHub API/push/merge path is simulated, `make` is not installed on this Windows host (the Python demo script was run directly), and no actual video was recorded.

## Phase 6 — packaging ✅ (local validation)

- Added a root Docker GitHub Action wrapper for `scan` and `fix`; `fix` remains dry-run unless `apply: "true"` is explicitly set.
- Added a manual example workflow with repository permissions, an MIT license, contribution guide, and root README quickstart.
- Added CI for Python 3.12 that installs the package and runs the test suite.
- Validation: `docker build -t flagsmith-sweep:local -f Dockerfile .` succeeded; the built container ran `sweep scan` against the live local Flagsmith instance in read-only mode. Full suite: 28 passed.
- **Could not verify:** Running the action on a hosted GitHub Actions runner or publishing a tagged action release; no GitHub credentials/repository were available.

## Phase 8 — limitations ✅

- README now states that experiment winners are report-only; supported languages are JS/TS/Python; rewrite scope is `if/else`, ternary, and simple early-return patterns; and code after an always-firing guard is left in place.
- Also documents dynamic keys, compound/else-if patterns, variant value selection, and the need for project-level checks.
- Documentation-only change; no additional runtime behavior was introduced.

## Phase 7 — submission materials ✅ (drafted)

- Reworded the tagline to “Sweep turns retired Flagsmith rollouts into reviewable code cleanup.”
- Added a timed 90-second demo script and a one-page submission summary mapped to use of Flagsmith, impact, creativity, and demo video.
- Both drafts explicitly state that the checked-in demo simulates GitHub and that the real GitHub flow is not yet verified.
- **Could not verify:** No video was recorded and no real GitHub PR was shown.

## Clean-machine quickstart rehearsal ✅

- Updated the README quickstart to create and activate a project-local virtual environment, install `./sweep[dev]`, and make `python scripts/demo.py` the primary demo command. `make demo` is documented as an optional shortcut.
- Added a POSIX shell variant and Windows PowerShell instructions for setting `GITHUB_TOKEN` only for one session using secure input, then removing it.
- Fresh-clone rehearsal exposed that this Windows host has `python` but no `py` launcher. The PowerShell venv command now uses `python`.
- The rehearsal also exposed a collision when the original Flagsmith stack was already running. The demo now checks the configured API host first and reuses it when reachable; otherwise it starts Compose.
- Cloned the committed project into a separate temporary folder, installed dependencies into its isolated venv, and ran the README demo. It started the local Flagsmith stack, seeded and scanned ten flags, produced the cleanup PR payload against the simulated local remote, completed the typed `MERGE` path, and retired the three rewritten flags. Runtime: 74.6 seconds after dependencies were installed.
- Repeated from another fresh clone with the original Flagsmith API already healthy. The demo reused that API, completed the same story in 37.1 seconds, and avoided the container-name/port collision. Reseeded the original instance afterward; all ten demo flag fixtures are present.
- The first attempt found the original local Flagsmith stack already running and occupying the fixed container name. Stopped those containers without deleting their data, completed the fresh-clone run, then restored the original stack from its existing volume.
- **Could not verify:** A truly cold Docker image download (the required images were already available locally), or real GitHub repository creation, push, or PR; the demo simulates GitHub and no real repository was touched.

## Final stretch — Step 3 Docker Action cold build ✅

- Pinned the Action image to the Python 3.12.16 slim Bookworm manifest digest and pinned the Debian Git package version; added Git because `sweep fix --apply` shells out to Git.
- Added a minimal `.dockerignore` so the image build context includes only the Dockerfile, Action adapter, and Sweep package.
- Configured `/github/workspace` as a system Git safe directory inside the image. A container running as UID 12345 against a root-owned mounted repository reported the expected safe directory and accepted `git status`.
- Built from a fresh local clone with `docker build --pull --no-cache`; then ran the Docker Action with GitHub-style `INPUT_*` variables, a mounted sample repository, a different container UID, and a local fake Flagsmith API. Dry-run planned three rewrites in one file and listed the two unsupported usages for human review. No real token or remote was used.
- **Could not verify:** Connectivity to a real Flagsmith server from a hosted Actions runner or Action publishing on GitHub. The fake API verified adapter wiring and output only.

## Final stretch — Step 4 CI and line endings ✅

- Pinned CI tests to Python 3.12.16 and added a separate Docker build job. The Docker job builds without cache and checks the mounted workspace as UID 12345, exercising the image's `safe.directory` setup.
- Added `.gitattributes` to force LF for text files. The Git-backed fix test no longer invokes Git's shell-backed fetch/push transport: it models the remote refs and push request with local Git plumbing while still checking branch, commit, auth environment, and PR content.
- Ran `.venv\Scripts\python -m pytest tests/ -q`: **28 passed**. Staging with `git add --renormalize .` produced no broad line-ending churn; only the intended CI/test files and `.gitattributes` are changed.
- **Could not verify:** The hosted CI jobs have not run on GitHub; the separate image build and ownership check are configured but await CI execution.

## Final stretch — Step 5 clean Linux Action workflow ⛔

- The exact blocker is recorded in `REAL_RUN.md`. The disposable Compose stack has no configured master key; `seed.py` obtains a user token, while the Action currently accepts only `master_key` and passes it as the Authorization header. A clean-runner proof would need to capture and pass that generated token or change the Action adapter; the user explicitly prohibited token handling and froze all code outside Step 1.
- No workflow was added and no token was requested, inspected, or used. The one-hour window began at 08:56 UTC; this blocker was identified before attempting any credentialed run.
- **Could not verify:** The requested clean Linux runner path and ten-flag Action assertions. Step 5 is incomplete and awaits the policy decision documented in `REAL_RUN.md`.

## Final stretch — Step 6 HTML report ⏭️

- Skipped as instructed because Steps 1–5 are not all complete. No HTML output option or other scan capability was added.
- **Could not verify:** Not applicable; this step is intentionally gated on Step 5 completion.

## Final stretch — Step 7 README verification pass ✅

- Kept `python scripts/demo.py` as the primary demo command and clarified that `make demo` is optional. Added the measured 74.6-second cold-stack and 37.1-second reused-stack timings, with the cached-image qualification.
- Added a verification section listing only completed checks and clearly marking the real GitHub PR test as **pending**. Kept the limitations section and added no runtime capability.
- **Could not verify:** A no-cache image-download timing, hosted CI, the blocked clean Linux Action workflow, or a real GitHub PR. The detailed blockers and manual actions are in `REAL_RUN.md`.

---
