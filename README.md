# Flagsmith Sweep

> Sweep turns retired Flagsmith rollouts into reviewable code cleanup.

Repositories: [Flagsmith Sweep](https://github.com/Ishant-kumar-singh/flagsmith-sweep) · [stale demo app](https://github.com/Ishant-kumar-singh/sweep-demo-app).

Sweep helps teams remove dead feature-flag branches after a rollout. It reads flag state from the Flagsmith Management API, finds supported usages with tree-sitter, and prepares a reviewable pull request. A flag is deleted from Flagsmith only after its cleanup PR is merged and someone runs `sweep retire --confirm`.

## Quickstart

Requirements: Docker Desktop with Docker Compose, Python 3.10+, and Git on your `PATH`. The first run downloads the Flagsmith images and can take several minutes.

From the repository root, create a virtual environment, install Sweep, and run the full local demo. On Windows PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e "./sweep[dev]"
python scripts/demo.py
```

On macOS or Linux, use the equivalent activation command:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e "./sweep[dev]"
python scripts/demo.py
```

The demo starts the local Flagsmith stack when its API is not reachable, or reuses the configured API if it is already running. It seeds ten example flags, scans the sample app, and runs `sweep fix --apply` against a temporary local Git remote. Review the proposed diff and type `MERGE` when prompted to simulate approval; Sweep then simulates the PR merge and retires only flags whose code it rewrote. GitHub is simulated, so this command creates no GitHub repository and makes no network push. Docker needs network access to download the images on its first run.

For the local simulation, `scripts/demo.py` can take its sample source from `SWEEP_DEMO_APP_PATH` and its simulated owner, repository, base branch, and cleanup branch from `SWEEP_DEMO_OWNER`, `SWEEP_DEMO_REPO`, `SWEEP_DEMO_BASE_BRANCH`, and `SWEEP_DEMO_BRANCH`. The defaults identify the public demo repository `Ishant-kumar-singh/sweep-demo-app` and its `main` base branch; these settings only label the simulated GitHub flow. For a real target, point `sweep fix --repo` at its checkout; Sweep reads owner/repository from that checkout's `origin` remote, and `--base` selects the PR base branch. See [env.example](env.example) and [the manual runbook](REAL_RUN.md).

If you have GNU Make installed, `make demo` is an optional shortcut for `python scripts/demo.py`.

In the clean-clone rehearsal, the demo took **74.6 seconds with a cold stack**
(the Compose containers had to start; Docker images were already cached) and
**37.1 seconds when reusing a running stack**. Image downloads on a machine with
no cached Flagsmith images add time and were not included in those measurements.

To run just a read-only scan against the local instance instead, start and seed Flagsmith, install Sweep as above, then log in and scan:

```powershell
docker compose up -d --wait
python seed/seed.py
$login = Invoke-RestMethod -Method Post -Uri http://localhost:8000/api/v1/auth/login/ -ContentType 'application/json' -Body '{"email":"admin@example.com","password":"supersecret123"}'
sweep scan --api-url http://localhost:8000/api/v1/ --token $login.key --min-age-days 0
```

`sweep scan` is read-only. To preview a cleanup diff, use `sweep fix` from a clean checkout. To publish a branch and pull request, add `--apply` and set `GITHUB_TOKEN` with repository contents and pull-request write access. Never use the local demo credentials outside a disposable development instance.

## Commands

```text
sweep scan [--repo PATH] [--project-id ID] [--api-url URL] [--master-key KEY | --token TOKEN]
sweep fix [same scan options] [--apply] [--github-token TOKEN] [--base BRANCH]
sweep retire --project-id ID --feature-id ID --pr-url URL [--confirm]
```

- `scan` classifies every observed feature and reports code usages for flags that may be safely cleaned up.
- `fix` prints a diff by default. `--apply` requires a clean Git working tree, commits supported rewrites on a new branch, pushes it, and opens a PR. It never merges automatically.
- `retire` requires `--confirm`, checks the PR is merged and its body names the target flag, then deletes that feature in Flagsmith.

## GitHub Action

This repository contains a Docker action at its root. It supports `scan` and `fix`; the default is dry-run. For real PR creation, use `command: fix`, `apply: "true"`, `github_token: ${{ github.token }}`, and grant `contents: write` plus `pull-requests: write`. The runner must be able to reach the configured Flagsmith API. See [the example workflow](.github/workflows/sweep-example.yml).

## Configuration

- `--api-url`: Management API root, defaulting to the local Compose instance.
- `--master-key`: Flagsmith master API key, including its required prefix.
- `--token`: Flagsmith user token (the seeded local quickstart obtains one through `/auth/login/`).
- `--project-id`: project to scan; omitted means the first visible project.
- `--min-age-days`: age gate; default is 30. The demo uses 0.
- `GITHUB_TOKEN`: token used for GitHub repository/PR API calls and Git HTTPS push authentication.

For a real `sweep fix --apply` run, use a GitHub token with contents and pull-request write access. In Windows PowerShell, set it only for the current session (and commands started from it), then remove it when finished:

```powershell
$secureToken = Read-Host "GitHub token" -AsSecureString
$env:GITHUB_TOKEN = [System.Net.NetworkCredential]::new("", $secureToken).Password
sweep fix --apply
Remove-Item Env:GITHUB_TOKEN
Remove-Variable secureToken
```

The environment variable is not saved permanently. Keep the token private and never commit it.

## Limitations

- **Experiment winners are report-only.** Sweep does not rewrite multivariate branches, even when a winning variant is known; those usages need human review.
- **Languages:** JavaScript, TypeScript, and Python only.
- **Rewrite patterns:** supported boolean checks are limited to `if/else`, ternary expressions, and simple early-return guards. Compound conditions, `else if` chains, dynamic flag names, value-based variant selection, and other shapes are left for human review.
- **Early returns:** when Sweep proves a guard always fires, it keeps the `return` but leaves the code after it in place. That code may be unreachable; Sweep does not remove it automatically.
- A successful rewrite means the tree-sitter pattern was recognized, not that the application has been compiled or its behavior tested. Review and run the project's own checks before merging.

## Development

```powershell
python -m pip install -e "./sweep[dev]"
python -m pytest tests/ -q
```

See [CONTRIBUTING.md](CONTRIBUTING.md) before opening a change. The project is MIT licensed; see [LICENSE](LICENSE).

## Verification status

- **Tests:** `python -m pytest tests/ -q` — 28 passed on the development Windows host.
- **Local demo:** clean-clone run completed in 74.6 seconds with a cold Compose stack; a second clean-clone run completed in 37.1 seconds while reusing the running stack. GitHub was simulated by a local bare repository.
- **Docker Action:** cold-built with `docker build --pull --no-cache`; a dry-run using GitHub-style `INPUT_*` variables, a mounted sample repository, a different container UID, and a fake local Flagsmith API planned three rewrites. This did not verify Flagsmith authentication or a hosted runner.
- **CI:** GitHub Actions run [46135205492](https://github.com/Ishant-kumar-singh/flagsmith-sweep/actions/runs/46135205492) passed both the Python test job and the cold Docker image build, including the different-user mounted-workspace check.
- **Real GitHub PR test: pending.** It remains pending until the manual run in [REAL_RUN.md](REAL_RUN.md) is completed and confirmed.
