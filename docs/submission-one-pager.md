# Flagsmith Sweep — submission summary

**Tagline:** Sweep turns retired Flagsmith rollouts into reviewable code cleanup.

## Use of Flagsmith

Sweep runs against Flagsmith’s Management API and classifies feature state across environments, including overrides, multivariate values, permanent tags, and age. The project includes a Docker Compose self-hosted instance and a seed script with ten representative flags. Its CLI and Docker GitHub Action scan a checked-out codebase and prepare cleanup diffs. A separate `retire` command checks for a matching merged Sweep PR and requires `--confirm` before deleting the feature. The implementation does not depend on Flagsmith’s paid Code References endpoint.

## Impact

Teams often leave flag checks behind after a rollout. Those branches add noise to tests and future changes. Sweep automates the repetitive part: it identifies flags whose boolean state is consistent across environments, finds supported call sites, and opens a reviewable cleanup. When state is mixed or affected by overrides, Sweep reports evidence and leaves the code alone. This is intended to make cleanup usable with self-hosted Flagsmith as well as other Management API instances.

## Creativity

Sweep treats flag retirement as a reviewable lifecycle: inspect state, transform supported code, merge a pull request, then remove the flag from Flagsmith. Tree-sitter parses source patterns rather than relying on text replacement. The human-review boundary is visible in the PR. Experiment winners are report-only, and unsupported syntax stays untouched; safety is part of the product’s behavior rather than a warning added after the rewrite.

## Demo video

The 90-second demo starts with the self-hosted instance and ten seeded flags, shows the scan evidence, then previews the source diff and needs-human entry. It follows a manual PR review and merge with an explicitly confirmed `sweep retire`, showing the flag disappear from Flagsmith. The checked-in demo currently uses a local bare Git remote and a simulated GitHub API response. A real GitHub PR run is still needed before claiming that portion has been demonstrated live.

