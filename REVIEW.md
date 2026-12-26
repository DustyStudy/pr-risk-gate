# Review rules

For Claude Code Review and `/code-review` on this repo. pr-risk-gate is a merge gate: its worst failure is a dangerous PR that merges with fewer human approvals than it should, or a PR that gets code execution or a secret in the gate job.

## Important

Report as Important, with the file and line, any change that:

- **Under-scores a dangerous change (false negative).** A path rule, glob, threshold, test-shrink check, secret pattern or `risk.py` parsing change that lets a workflow, CI or dev-tooling file, infrastructure, auth, dependency or deleted test rate lower than before. Show the path or diff that now rates lower.
- **Lets the AI lower a rating, or reads its free text.** The final risk must stay the higher of rules and AI, and only schema-validated structured output may be read (SPEC rules 2 to 4). Any path where an AI error, timeout, oversized diff or bad reply does not end as high.
- **Lets an untrusted PR run code or read a secret in a privileged context.** Executing anything from the `target` checkout, `${{ github.event.* }}` in a `run:` block, a PR-controlled file acting as config (npm, git attributes, diff drivers), a secret in a step that does not need it, or a third-party action added to the gate job or to any `pull_request_target` / `workflow_run` job.
- **Counts an approval that SPEC rule 7 says must not count**, or lets an older or non-App check stand (rules 8 and 9).
- **Weakens workflow hardening.** An action not pinned to a full SHA, a dropped harden-runner or a move from `egress-policy: block` to `audit` in the gate job, a new allowed endpoint without a live run, wider `permissions:`, `persist-credentials` not false, a removed checksum or `--require-hashes`.
- **Bumps the Claude Code CLI pin (`.github/claude-code/`) or an action without a live gate run** that shows the egress block still holds.
- **Weakens the checks themselves.** `scripts/check.sh`, the tests, `ci.yml`, `.claude/` or this file: a skipped test, a looser assertion, a check that can pass having checked nothing, or an `if:` that can skip a required job.

## What broke before

Use these as the bar for "Important"; each one shipped and was fixed later ([CHANGELOG.md](CHANGELOG.md) and the PRs).

- Code that CI or dev tooling runs (`Makefile`, local `action.yml`, `conftest.py`, `.claude/`, package-manager config) rated low and could merge with no human (#35).
- The cached rating was not bound to the merge base, so a moved base reused an old rating (#35).
- Path collapse and a rename-blind patch diff let a change rate on the wrong paths, and the CLI wait was unbounded (#25).
- A secret the model quoted from the diff showed in the check run (R3, #29).
- The gate job's egress was on audit, so a compromised npm package could send the keys anywhere (R5, #27).
- Submodule, rename and stale-base cases rated wrong (#12). Policy and exception details leaked into risk output (#11).
- The failure step could post a generic error over a posted verdict (listing race, fixed with `--verdict-posted`).

## Evidence

Every finding names the file and line and the input that goes wrong (a path, a diff, an event). No finding from a guess about code you did not read.

## Skip

- `.github/claude-code/package-lock.json` and other lockfiles, except a version or hash change (then the CLI-bump rule applies).
- Findings those tools report themselves: shellcheck and ruff style, zizmor, gitleaks and Trivy hits, Scorecard. A passing tool never ends review of what the code does: a lint-clean script that sends a key to a new endpoint is still Important. Changes that weaken a check are Important (above).
- Wording in docs, unless it contradicts SPEC.md or the code.

## Nits

At most 5 nits per review. Do not open new review rounds for nits alone.
