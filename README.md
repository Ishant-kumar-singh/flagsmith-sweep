# Flagsmith Sweep

> Sweep turns retired Flagsmith rollouts into reviewable code cleanup.

Sweep helps teams remove dead feature-flag branches after a rollout. It reads flag state from the Flagsmith Management API, finds supported usages with tree-sitter, and prepares a reviewable pull request. A flag is deleted from Flagsmith only after its cleanup PR is merged and someone runs `sweep retire --confirm`.

## One-minute quickstart

Requirements: Docker Compose, Python 3.10+, Git, and a Flagsmith Management API token.

```bash
docker compose up -d --wait
python seed/seed.py
python -m pip install -e ./sweep

# The seeded local account is for development only.
TOKEN=$(curl -sS -X POST http://localhost:8000/api/v1/auth/login/ \
  -H 'Content-Type: application/json' \
  -d '{"email":"admin@example.com","password":"supersecret123"}' | python -c 'import json,sys; print(json.load(sys.stdin)["key"])')
sweep scan --api-url http://localhost:8000/api/v1/ --token "$TOKEN" --min-age-days 0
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

For the repeatable local story, install the Python dependencies and run `make demo`. This starts the local stack, seeds flags, scans a sample app, shows the rewrite, waits for a typed `MERGE`, and simulates the GitHub PR and merge against a local bare Git remote. The demo does not contact GitHub.

## GitHub Action

This repository contains a Docker action at its root. It supports `scan` and `fix`; the default is dry-run. For real PR creation, use `command: fix`, `apply: "true"`, `github_token: ${{ github.token }}`, and grant `contents: write` plus `pull-requests: write`. The runner must be able to reach the configured Flagsmith API. See [the example workflow](.github/workflows/sweep-example.yml).

## Configuration

- `--api-url`: Management API root, defaulting to the local Compose instance.
- `--master-key`: Flagsmith master API key, including its required prefix.
- `--token`: Flagsmith user token (the seeded local quickstart obtains one through `/auth/login/`).
- `--project-id`: project to scan; omitted means the first visible project.
- `--min-age-days`: age gate; default is 30. The demo uses 0.
- `GITHUB_TOKEN`: token used for GitHub repository/PR API calls and Git HTTPS push authentication.

## Limitations

- **Experiment winners are report-only.** Sweep does not rewrite multivariate branches, even when a winning variant is known; those usages need human review.
- **Languages:** JavaScript, TypeScript, and Python only.
- **Rewrite patterns:** supported boolean checks are limited to `if/else`, ternary expressions, and simple early-return guards. Compound conditions, `else if` chains, dynamic flag names, value-based variant selection, and other shapes are left for human review.
- **Early returns:** when Sweep proves a guard always fires, it keeps the `return` but leaves the code after it in place. That code may be unreachable; Sweep does not remove it automatically.
- A successful rewrite means the tree-sitter pattern was recognized, not that the application has been compiled or its behavior tested. Review and run the project's own checks before merging.

## Development

```bash
python -m pip install -e "./sweep[dev]"
python -m pytest tests/ -q
```

See [CONTRIBUTING.md](CONTRIBUTING.md) before opening a change. The project is MIT licensed; see [LICENSE](LICENSE).

