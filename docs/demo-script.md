# 90-second demo script

**Tagline:** Sweep turns retired Flagsmith rollouts into reviewable code cleanup.

| Time | Show | Say |
|---|---|---|
| 0:00–0:10 | Sample app with a stale `legacy_banner` check | “A rollout can be over while its flag branches stay in the codebase. Sweep helps clean up that gap.” |
| 0:10–0:22 | Local Flagsmith stack and the seeded project | “This is a self-hosted Flagsmith instance. Sweep reads the Management API directly; it doesn’t depend on a paid code-reference service.” |
| 0:22–0:40 | Run `sweep scan` and show the ten verdict rows | “Enabled everywhere, disabled everywhere, overrides, multivariate flags, and permanent tags each get evidence. Unsure flags are reported without edits.” |
| 0:40–1:02 | Run `sweep fix`; show the diff and PR body | “The diff keeps the active path and removes the dead branch. The compound condition is left alone and listed for human review. `fix` is dry-run unless I explicitly add `--apply`.” |
| 1:02–1:15 | Review and merge the cleanup PR | “A person reviews and merges the cleanup. Sweep never auto-merges.” |
| 1:15–1:25 | Run `sweep retire` with the merged PR URL and `--confirm`; show the flag absent in Flagsmith | “Only after the matching cleanup PR is merged, and after explicit confirmation, does Sweep delete the flag.” |
| 1:25–1:30 | README limitations section | “Experiment winners stay report-only. Sweep keeps the scope narrow and reviewable.” |

**Recording note:** The checked-in `make demo` path simulates GitHub with a local bare remote; it does not create a real PR. For a submission video that shows a GitHub PR, use a disposable GitHub repository and a configured token, then record the actual run. The live GitHub flow has not yet been verified.
