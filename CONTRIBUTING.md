# Contributing

Thanks for helping make safe feature-flag cleanup easier to review.

## Before you start

- Open an issue for a substantial change so we can agree on the behavior first.
- Keep changes within the current scope: Flagsmith Management API, JavaScript/TypeScript and Python, and the supported rewrite patterns.
- Never include API keys, access tokens, `.env` files, or real customer source code in an issue or pull request.

## Local setup

```bash
python -m pip install -e "./sweep[dev]"
python -m pytest tests/ -q
```

For API changes, verify behavior against a disposable self-hosted Flagsmith instance. For rewriter changes, add a golden-file case under `tests/golden/` and a corresponding entry in `tests/test_golden.py`. For CLI behavior, add a regression test that does not require network access.

## Pull requests

- Explain the behavior change and any safety implications.
- Include tests for bugs fixed and supported patterns changed.
- Keep dry-run as the default; never add auto-merge or delete a flag before its cleanup PR is merged.
- Update `STATUS.md` when a project phase or verified milestone changes.
- CI must pass before merge.
