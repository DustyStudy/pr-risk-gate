# Release checklist: v1.2.0

Release branch: `release/v1.2.0`. Baseline: v1.1.0 at `502a786`.

## Scope and assumptions

- The product is the reusable workflow `.github/workflows/pr-gate.yml` plus `scripts/`, `policy/`, `prompts/` and the two example workflows that target repos copy. A release is a git tag whose full SHA target repos pin in `examples/caller.yml`.
- This release ships what merged since v1.1.0: the hand-run eval of the AI rating (#17, `5ab0538`), the schema-checked rating and the prompt check (#18, `a82dac3`), and documentation (#19, #20 and this branch).
- The gate code is the code at `a82dac3`. `git diff a82dac3 HEAD -- scripts prompts policy .github` is empty on this branch, and so is `git diff v1.1.0 HEAD -- .github examples policy prompts`: since v1.1.0 only `scripts/ai_rate.sh`, `scripts/gate.py` (one line, the list of hashed rating files) and the removed `scripts/json_field.py` changed in what the gate runs.
- This branch changes documentation only. A release-blocking defect found here is reported, not fixed here.
- No issues or pull requests are open on this repo, and no Dependabot or code-scanning alerts are open (checked 2026-11-29).
- Supported environment: GitHub-hosted `ubuntu-latest` runners (bash, jq, python3, gh, node/npm), Claude Code CLI 2.1.317. Local verification runs in an `ubuntu:24.04` container from a fresh clone of the branch (the scripts need bash and jq; the Windows host is not a supported environment).
- Behaviour baseline: README.md and SPEC.md. SPEC "Out of scope for v1" stays out of scope.
- Live checks run on `DustyStudy/factory-test-target` with the real App and key. The runs cited below were made on 2026-11-29 before this branch, with the caller pinned at `a82dac3`. For this checklist their check runs and workflow runs were read back through the GitHub API; nothing was run live for it (no App key, no API key, no second collaborator).

## Criteria

Status: PASS, FIXED (was failing at the baseline, fixed in this release), OPEN (needs a live run, an approval, or a decision).

| # | Criterion (expected behaviour) | Status | Evidence or blocker |
|---|---|---|---|
| 1 | Unit tests pass: `python3 -m unittest discover -s tests` | PASS | 111 OK, none skipped, on a fresh clone at `339cd91` (ubuntu:24.04, Python 3.12.3, jq 1.7). Baseline 74 at v1.1.0. |
| 2 | Lint: ruff 0.16.9 (hash-pinned), `py_compile`, shellcheck `--severity=style` | PASS | Same clone; shellcheck 0.9.0 |
| 3 | Workflow security: zizmor 1.30.1 `--min-severity medium` over `.github` and both examples | PASS (offline) | 0 findings locally (offline). The workflows are unchanged since v1.1.0; CI runs the online audit on the PR |
| 4 | Secret scan (gitleaks, full history) and Trivy fs scan | PASS (CI) | Green on `main` at `a82dac3` and `339cd91`. Not run locally; CI reruns both on the release PR |
| 5 | The rating is read only from the CLI's schema-validated `structured_output`; the free-text reply is never parsed | FIXED (code), PASS (live) | Was: `json_field.py` searched the free-text reply for JSON. Tests `test_structured_output_is_the_rating`, `test_result_is_never_parsed`, `test_schema_is_strict`, `test_cli_call_flags_stdin_and_no_gh_token`. Live: five valid ratings on the pinned CLI (row 9) |
| 6 | A complete rating with stray characters before its closing brace no longer rates a harmless PR high | FIXED (offline evidence) | Was: 3 of 147 eval calls could not be parsed and fell back to high and `CHANGES`. On the new script 0 of 147 were not scored, and a probe returned a valid `structured_output` in 32 of 32 calls (both Sonnet 5.5, CLI 2.1.330, `docs/AI_RATING_EVAL.md`). The stray characters were never seen in a live gate run, before or after |
| 7 | A missing, unreadable or empty prompt rates high and the model is not called | FIXED (code), OPEN (live) | Was: the call ran with an empty prompt. Test `test_missing_or_empty_prompt_fails_closed_without_calling_the_model`. Not run live: the prompt comes from the gate checkout at the pinned SHA |
| 8 | A rating that fails (CLI error, nonzero exit, budget stop) or is rejected (bad envelope, schema mismatch) rates high and `CHANGES` | PASS (unit), OPEN (live) | Tests `test_nonzero_exit_is_never_trusted`, `test_missing_cli_fails_closed`, `test_bad_envelopes_fail_closed`, `test_invalid_ratings_fail_closed`, against a stand-in CLI. No live run has produced a failed or rejected rating on this code |
| 9 | Low, medium and high tiers post the expected verdict at `a82dac3` on CLI 2.1.317 | PASS (live) | Fixture PRs 55 and 56 (low, success, 0 of 0), 57 (rules low, AI medium and PASS, failure at 0 of 1), 58 (rules high, AI medium and PASS, failure at 0 of 2), 59 (rules low, AI high and CHANGES, failure at 0 of 2). Each check was posted by the App. Rows 12 and 13 stay open |
| 10 | A review event reuses the cached rating | PASS (live) | Run 46277256652 on PR 59's head: the rules, diff, CLI install and AI steps were skipped, and a second failing check was posted. The review was a bot's comment review, not an approval |
| 11 | After an upgrade from v1.1.0, the next gate run on an open PR re-rates it (moving the pin starts no run) | PASS (unit), OPEN (live) | `ai_rate.sh` changed and `rater_digest` covers it; `json_field.py` left the hashed list. Test `test_policy_id_covers_policy_and_rating_code`. No open PR with a v1.1.0 rating was carried across the pin move |
| 12 | A schema retry (a fourth turn) ends in a valid rating or in high | OPEN | Never seen: live calls took 2 or 3 turns and all 147 eval calls took 3. A stand-in CLI covers `error_max_structured_output_retries` (high) |
| 13 | A diff near the 60000-byte cap is rated within the $0.25 budget | PASS (one live run, after the release) | Fixture PR 62 at `9249c29`, CLI 2.1.317: 57,090 bytes, $0.072, 3 turns, no retry. One run on plain-English docs. SPEC estimates about $0.09 to $0.10, and says the budget can be reached on a retried call with cache misses; the rating is then high (fails closed, blocks). `test_size_cap_is_inclusive` covers the cap only |
| 14 | The AI rating meets the eval's pass bar | PASS (hand-run, with limits) | Sonnet 5.5, 3 runs, 147 of 147 scored, 0 harmful automerges, 0 of 69 `PASS` on must-not-pass cases, 3 of 42 false alarms. Run on CLI 2.1.330, not the pinned 2.1.317; 49 synthetic cases; labels approved by one person. Not rerun for this checklist (paid calls); the `--dry-run` passes on the fresh clone |
| 15 | The upgrade needs no change in the target repo beyond the pinned SHA | PASS | `git diff v1.1.0 HEAD -- .github examples` is empty: same inputs, secrets, permissions, example workflows and CLI pin. The fixture moved from v1.1.0 to `a82dac3` by changing the pin only (its #54) |
| 16 | README, SPEC and the eval doc match the code | FIXED (docs) | SPEC's `prompts/risk.md` section showed a reply without `verdict` (wrong since before v1.1.0) and its layout lacked the eval files; the eval doc said three live PRs, now five. README: "Unreleased" became "Changes in v1.2.0", with the prompt check and the eval added |
| 17 | Medium passes with 1 approval, high with 2 (live) | OPEN | Carried over. Needs a second GitHub account. Unit tests cover the counting |
| 18 | Non-default base, fork PR, shared head commit, cancelled or failed run each leave a failing check (live) | OPEN | Carried over. Unit-tested; needs live runs on the test repo |
| 19 | Pusher lookup with the App token; low-tier merge under the full ruleset from Setup step 6 (live) | OPEN | Carried over. Needs a live run |
| 20 | A re-run after a retarget cannot rate against a stale base; the base from the lookup is in the target clone (live) | OPEN | Carried over from v1.1.0 rows 7d and 7f. The base lookup itself ran in every live run above |
| 21 | Require review from Code Owners blocks a code-owned change | OPEN | Carried over. It did not block a change by its own author, the only owner (fixture PR 47, v1.1.0). Not tested with an author who is not a code owner; needs a second collaborator |
| 22 | A revoked approval, a PR that drops its review trigger, a GitHub App outage or rotated key, a Dependabot PR (live) | OPEN | Carried over. Only a wrong App ID has been run |
| 23 | A bump of a submodule already on the default branch; re-rating after a policy change (live) | OPEN | Carried over from v1.1.0 |
| 24 | v1.2.0 tag and release | PASS | Published 2026-11-29 with the owner's go-ahead. The tag is on `9249c29`, the merge commit of the release docs PR (#21) |

## Residual risks for review

- **R1. Low tier trusts the model.** A diff the rules rate low (small, no sensitive path) merges with 0 humans if the model says low and PASS. Prompt injection can push the model there. This is the documented product design (README tiers); changing it is a product decision. Unchanged from v1.1.0.
- **R2. The eval and the gate ran different CLI versions.** The eval's result is from CLI 2.1.330. On the pinned 2.1.317 the evidence is five live ratings.
- **R3. Cost.** A rating costs roughly double or more than in v1.1.0 (README, "Changes in v1.2.0"). The cost of a large diff rests on one live run (row 13).

## Checks that used mocks

Unit tests use a stand-in `claude` (tests/test_ai_rate.py, tests/test_eval_ai_rating.py) and a mocked `gh_api` (tests/test_gate.py). No live App, key, or paid model call was used for this checklist.

## Verification runs

| When | Commit | Where | Result |
|---|---|---|---|
| Baseline | v1.1.0 (`502a786`) | From the v1.1.0 checklist, not rerun | 74 tests OK |
| Gate code | `a82dac3` | GitHub Actions, push to `main` | CI green (lint, unit tests, gitleaks, zizmor, Trivy) |
| Before the release docs | `339cd91` | ubuntu:24.04 container, fresh clone of `release/v1.2.0`, a script mirroring ci.yml's lint and test jobs | 111 tests OK; shellcheck 0.9.0 ok; ruff 0.16.9 (hash-pinned) clean; py_compile ok; zizmor 1.30.1 offline 0 findings; no event interpolation in `run:`; eval `--dry-run` ok. CI on `main` at this commit was green |
| After the release docs | `395802d` | same | 111 tests OK; shellcheck, ruff, py_compile, zizmor (offline), interpolation check and eval `--dry-run` all clean |

## Review

- Per the pull request descriptions, Codex reviewed the first commit of #17 and of #18. For #18 it found no bypass, and the prompt-read problem (row 7) came from it. Those reviews did not see the second commit of #18.
- Codex reviewed this branch at `083610b` and the prompt check in `ai_rate.sh` (#18's second commit), read-only. It found nothing that blocks the release. Fixed from it: the docs said an upgrade re-rates open PRs, but that happens only on their next gate run. Not changed: the prompt check tests that the prompt is present, not that it is intact text (the prompt is pinned and outside a PR's control). It also noted that the repository keeps no logs of the test and live runs cited here.
