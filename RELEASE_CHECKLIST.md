# Release checklist: v1.6.0 (minor)

From branch `feat/major-bump-approval` (PR 50), on top of v1.5.0 (`1040ab8`). One change, [CHANGELOG.md](CHANGELOG.md): a person's approval can clear a new major version. It loosens the gate. No setup, permission or secret changes. The prompts changed, so cached ratings are not reused.

| # | Criterion | Status | Evidence |
|---|---|---|---|
| 1 | Unit tests, lint and CI | PASS | 165 unit tests pass or skip on Windows 11 (2 skipped); CI green on PR 50 at `07a9184` |
| 2 | A Dependabot major bump gets `MAJOR`, fails with no approval and passes with one | PASS (live) | Fixture PR 91 at `07a9184` |
| 3 | `MAJOR` is refused without the Dependabot or hashes prompt, and always needs a person | PASS (unit) | `tests/test_ai_rate.py`, `tests/test_gate.py`; a reviewer also ran `decide` over 360 combinations |
| 4 | The prompts give the right verdict | PASS (offline) | 13 real and edited diffs, twice each, with the gate's model: 26 of 26. Not through the gate itself |
| 5 | A major bump made by hand needs one person, and two where Claude may not approve | PASS (live), after the release | Fixture PRs 107 and 108 at `c2c6d59`: 0 of 1 and 0 of 2. Not run to a pass (needs a second account). A tier above the one `ai_approves` names is still not run live; it uses the same check as PR 108 |
| 6 | Security review | PASS | One Claude review and one Codex review (gpt-6-sol). Both found that one checked hash opened `MAJOR` for unchecked bumps in the same PR; fixed in `07a9184`, by the prompt only. The fix had no further independent review |
| 7 | v1.6.0 tag and release; fixture re-pinned | See the GitHub release | Tag on the squash commit of PR 50; the fixture's caller moves from `07a9184` to it |

# Release checklist: v1.5.0 (minor)

From branch `feat/v1.5.0` (PR 46), on top of v1.4.1 (`ac4daf6`). [CHANGELOG.md](CHANGELOG.md) lists the three changes. No setup, permission or secret changes; the gate job may now also reach `pypi.org`. The prompts changed, so cached ratings are not reused.

| # | Criterion | Status | Evidence |
|---|---|---|---|
| 1 | Unit tests, lint and CI | PASS | 161 unit tests pass or skip on Windows 11 (2 skipped); CI green on PR 46 at `a21bb6c` |
| 2 | Hashes that PyPI publishes are verified, and a wrong one is refused | PASS (live) | Fixture PRs 101 and 102 at `a21bb6c` |
| 3 | The same check against npm | PASS (live) | Fixture PR 103 at `a21bb6c`: a correct hash only; a wrong npm hash is covered by unit tests |
| 4 | "Update branch" on a Dependabot PR keeps its prompt, and so does a rebase | PASS (live) | Fixture PRs 88 and 90 at `a21bb6c` |
| 5 | A merge while the gate starts leaves no red check | PASS (live) | Fixture PR 90 at `a21bb6c` |
| 6 | Security review | PASS | Independent Claude reviews and two Codex reviews (gpt-6-sol) of the three changes, then a Claude review of the build that includes v1.4.1: nothing Medium or above. Its two Low findings are fixed in `a21bb6c`, and the reviewer confirmed the fixes. Codex did not see that build |
| 7 | v1.5.0 tag and release; fixture re-pinned | See the GitHub release | Tag on the squash commit of PR 46; the fixture's caller moves from `a21bb6c` to it |

# Release checklist: v1.4.1 (patch)

From `main` at `45df20a` (squash of PR 48). Ships the fixes from a security review of v1.4.0 (PRs 47 and 48, [CHANGELOG.md](CHANGELOG.md)). No permission or secret changes. The policy changed, so cached ratings are not reused.

| # | Criterion | Status | Evidence |
|---|---|---|---|
| 1 | Unit tests, lint and CI | PASS | 146 unit tests pass or skip on Windows 11 (2 skipped); CI green on PR 48 at `f98d2d7` and on `main` at `45df20a` |
| 2 | An honest PR on an updated branch passes | PASS (live) | Fixture PR 96 at `abbd0f3` |
| 3 | A change undone inside the PR, and an LFS pointer, rate high, and Claude's PASS does not approve them | PASS (live) | Fixture PRs 97 and 98 |
| 4 | Merge-base check, bot push, fork PR on the same commit, Dependabot push entries | PASS (unit) | `tests/test_gate.py`; not run live |
| 5 | No rating is lower than in v1.4.0 | PASS | 947 merged PRs from 10 repos rated with both |
| 6 | Security review | PASS | Three rounds, each finding re-tested by a second reviewer, and two Codex reviews (gpt-6-sol). No confirmed High or Medium finding is open. The round 3 fixes had no further independent review. What is not closed is in [Known limits](docs/SECURITY_MODEL.md#known-limits) |
| 7 | v1.4.1 tag and release; fixture re-pinned | See the GitHub release | Tag on the squash commit of the release PR; the fixture's caller moves from `45df20a` to it |

# Release checklist: v1.4.0 (minor)

From `main` at `9041322` (squash of PR 42). Ships the opt-in Claude approver, the Dependabot prompt, and the fixes merged since v1.3.2 ([CHANGELOG.md](CHANGELOG.md)). `ai_approves` defaults to `none`, which keeps the v1.3.2 approval rules and token permissions.

| # | Criterion | Status | Evidence |
|---|---|---|---|
| 1 | Unit tests, lint and CI | PASS | 127 unit tests pass or skip on Windows 11 (2 skipped); CI (lint, tests, gitleaks, zizmor, Trivy, CodeQL) green on PR 42 at `421e73f` |
| 2 | Claude's PASS replaces the human approvals up to `ai_approves`, and the App posts one review per commit | PASS (live) | Fixture PRs 77, 78, 79 at `350e5f4` |
| 3 | A `CHANGES` verdict blocks whoever approves | PASS (live) | Fixture PR 80 at `350e5f4` |
| 4 | Dependabot PRs: secrets readable, PR recognized, prompt applied | PASS (live) | Fixture PR 82 at `714c69b`; `git diff 714c69b 9041322` touches README.md only |
| 5 | A routine Dependabot bump is approved live | OPEN | Offline only: 6 of 6 routine bumps passed |
| 6 | Security review | PASS | Two independent review rounds and one Codex review (gpt-6-sol). Important findings fixed: an author dismissing a request for changes, an objector missed by the association filter, a squash-merged commit passing as Dependabot's. Codex: nothing Important, one README wording fix |
| 7 | v1.4.0 tag and release; fixture re-pinned | See the GitHub release | Tag on the squash commit of the release PR; the fixture's caller moves from `714c69b` to it |

Rows 12 and 13 of the v1.3.0 checklist stay OPEN, except the Dependabot PR (row 4 here). R1 now reaches every tier the owner sets in `ai_approves`.

# Release checklist: v1.3.2 (patch)

Patch release for residual risk R3, from `main` at `179e838` (squash of PR 29). Only `gate.py` (display and cache marker) and its test change; the rater files and the policy are unchanged, so `policy_id` and cached ratings are unchanged. Released with the owner's go on 2026-12-04.

| # | Criterion | Status | Evidence |
|---|---|---|---|
| 1 | Unit tests, lint and CI | PASS | 117 tests OK; CI (lint, tests, gitleaks, zizmor, Trivy, CodeQL) green on PR 29 |
| 2 | AI reason redacted in the summary and the marker | PASS (unit) | `PayloadTests.test_ai_reason_is_redacted_in_summary_and_marker`; no live run with a secret in a reason |
| 3 | v1.3.2 tag and release; fixture re-pinned | See the GitHub release | Tag on the squash commit of the release PR; fixture caller moves from v1.3.1 to it |

R3 below is now FIXED in v1.3.2.

# Release checklist: v1.3.1 (patch)

Patch release for residual risk R5, from `main` at `0663609` (squash of PR 27, branch `fix/r5-egress-block`). Gate code identical to the live-tested `207949c` (`git diff 207949c 0663609` touches Markdown only). Released with the owner's go on 2026-12-04.

| # | Criterion | Status | Evidence |
|---|---|---|---|
| 1 | Unit tests, lint and CI | PASS | 116 tests OK in an `ubuntu:24.04` container; CI (lint, tests, gitleaks, zizmor, Trivy, CodeQL) green on PR 27 at its final commit |
| 2 | Gate job egress blocked and proven live | PASS | Fixture PR 70, caller pinned to `207949c`: gate run https://github.com/DustyStudy/factory-test-target/actions/runs/47357990047 passed; harden-runner logged calls only to the four allowed endpoints and blocked none; no telemetry call |
| 3 | Trigger still fires on a public repo | PASS | GitHub blocks `pull_request_target` on public repos by default since 2026-12-02; with a repository Actions event policy allowing it, `pr-trigger` ran and fired the gate. Documented in [Known limits](docs/SECURITY_MODEL.md#known-limits) |
| 4 | v1.3.1 tag and release; fixture re-pinned | See the GitHub release | Tag on the squash commit of the release PR; the fixture's caller moves from the branch pin `207949c` to the tag's commit |

The v1.3.0 checklist below is unchanged except for R5 and G3, now FIXED.

# Release checklist: v1.3.0

Released as v1.3.0 at `0523965` (squash of PR 25, branch `release/v1.3.0`). Baseline: `main` at `5ba3c4f` (v1.2.0 plus the docs-only #23 and #24). The v1.2.0 checklist is in git at tag `v1.2.0`.

## Scope and assumptions

- The product is the reusable workflow `.github/workflows/pr-gate.yml` plus `scripts/`, `policy/`, `prompts/` and the two example workflows. A release is a git tag whose full SHA target repos pin in `examples/caller.yml`.
- This release fixes the bugs found in a security review of the v1.2.0 gate code (2026-12-01) and ships the docs merged since v1.2.0. No new features.
- No issues, pull requests, Dependabot alerts or code-scanning alerts were open on 2026-12-01.
- Supported environment: GitHub-hosted `ubuntu-latest` runners (bash, coreutils, jq, python3, gh, node/npm), Claude Code CLI 2.1.317. Local verification runs in an `ubuntu:24.04` container from a fresh clone (the Windows host is not a supported environment).
- Live checks need the App key, the Anthropic key and the fixture repo `DustyStudy/factory-test-target`; several need a second GitHub account. Row 11 ran live on 2026-12-02 with the owner's go; the rows that need a second account did not.

## Criteria

Status: PASS, FIXED (failing at the baseline, fixed here), OPEN (needs a live run, an approval, or a decision).

| # | Criterion (expected behaviour) | Status | Evidence or blocker |
|---|---|---|---|
| 1 | Unit tests pass: `python3 -m unittest discover -s tests` | PASS | 115 OK at `bc68273` from a fresh clone (ubuntu:24.04, Python 3.12.3, jq 1.7). Baseline 111 at `5ba3c4f`; +4 regression tests |
| 2 | Lint: ruff 0.16.9 (hash-pinned), `py_compile`, shellcheck `--severity=style` | PASS | Clean at `bc68273` (ruff 0.16.9 hash-pinned, shellcheck 0.9.0, py_compile) |
| 3 | Workflow security: zizmor 1.30.1 `--min-severity medium` over `.github` and both examples | PASS (offline) | 0 findings at `bc68273` offline; workflows unchanged since v1.2.0. CI runs the online audit on the PR |
| 4 | Secret scan (gitleaks, full history), Trivy fs scan, CodeQL | PASS (CI) | All green on PR 25 at `6bd379c`: lint, unit tests, gitleaks, zizmor (online), Trivy, CodeQL |
| 5 | Files whose names differ only by invalid UTF-8 bytes count as distinct files (size tier, test-shrink check) | FIXED | B1, `8ac0fc2`. `test_paths_differing_by_invalid_utf8_stay_distinct`: before the fix `(low, 1 file)`, after `(medium, 11 files)`. jq turns the `\udcXX` escapes into U+FFFD when it combines the rating, so gate.py never sees a lone surrogate (checked with jq 1.7) |
| 6 | A test renamed and shrunk rates high whatever the runner's `diff.renames` setting | FIXED | B2, `8ac0fc2`. `test_renamed_shrunk_test_with_renames_off`: low before, high after |
| 7 | A hung Claude CLI ends in an AI rating of high and `CHANGES` within the timeout, not a job timeout | FIXED | B3, `8ac0fc2`. `test_hung_cli_times_out_and_fails_closed`: hung until the test limit before; high and `CHANGES` in about 1 s after. A CLI that ignores SIGTERM is killed 10 s later and reports "CLI exit 137" (still high) |
| 8 | Security review of gate.py and the workflows | PASS | Independent reviewer: no bypass of the check. G1 fixed by a test, G2 and the re-run case documented in Known limits, G3 is residual risk R5 |
| 9 | The upgrade needs no change in the target repo beyond the pinned SHA | PASS | `git diff 5ba3c4f 6bd379c -- .github examples policy prompts` is empty: same inputs, secrets, permissions and CLI pin. Confirmed live: the fixture moved by changing the pin only (its PR 64). Open PRs get one fresh AI rating (rater digest changed) |
| 10 | README, SPEC and the checklist match the code | PASS | Regression reviewer checked README, SPEC and this file against the code at `bc68273` |
| 11 | Live: the release candidate posts the expected verdict for low, medium and high on the fixture | PASS (live) | Fixture pinned to `6bd379c` by its PR 64 (pin change only), 2026-12-02. [PR 65](https://github.com/DustyStudy/factory-test-target/pull/65) one docs file: low, AI low and PASS, success at 0 of 0 (run 46912944774, 3 turns, $0.0050). [PR 66](https://github.com/DustyStudy/factory-test-target/pull/66) 11 docs files: rules medium, AI low and PASS, failure at 0 of 1 (run 46912972382, 3 turns, $0.0085). [PR 67](https://github.com/DustyStudy/factory-test-target/pull/67) test renamed and cut by one test: rules high "test file shrunk: tests/test_greeting.py", AI high and CHANGES, failure at 0 of 2 (run 46912974484, 3 turns, $0.0062). Each check was posted by the App; each run checked out the gate at `6bd379c`. The test PRs were closed unmerged. B1 and B3 cannot be triggered on a hosted run on purpose (non-UTF-8 file names, a hung CLI) and stay unit-tested |
| 12 | Live, carried over: medium passes with 1 approval, high with 2; Require review from Code Owners holds a security-owned change (T1 to T5 in `docs/SECOND_MAINTAINER_TEST_PLAN.md`) | OPEN | Needs a second (and for high, third) GitHub account |
| 13 | Live, carried over: non-default base, fork PR, shared head commit, cancelled or failed run, retarget, revoked approval, App outage or rotated key, Dependabot PR, submodule bump, policy-change re-rate, schema retry | OPEN | Unit-tested; needs live runs |
| 14 | v1.3.0 tag and release | PASS | Published 2026-12-02 with the owner's go. PR 25 was squash-merged as `0523965`; its tree is identical to `fb37bab` and its gate code to the live-tested `6bd379c`. CI and CodeQL green on `main` at `0523965` before tagging. The fixture is re-pinned to `0523965` by its PR 68 |

## Bugs and vulnerabilities

| ID | Finding | Source | Status |
|---|---|---|---|
| B1 | `risk.py` decoded paths with UTF-8 `replace`, so distinct invalid-UTF-8 names collapsed into one: eleven files could rate low as one file | Codex review | FIXED in `8ac0fc2` |
| B2 | `risk.py` passed `-M` to the raw diff but not the patch diff; with `diff.renames=false` a renamed, shrunk test missed its high floor | Codex review | FIXED in `8ac0fc2` |
| B3 | `ai_rate.sh` had no CLI timeout; a hang ran into the 15-minute job timeout instead of the fail-closed fallback (SPEC rule 3) | Codex review | FIXED in `8ac0fc2` |
| G1 | The workflow failure step hard-codes the check name instead of reading `policy.check_name`; a renamed check would leave an old success standing | Gate reviewer | Latent (names match). FIXED by a test that pins the two together (`test_workflow_failure_step_uses_the_policy_check_name`, fails when they differ) |
| G2 | An outsider's fork PR whose head is the same commit as an open same-repository PR makes the gate post a failure on that commit | Gate reviewer | Blocks merges, never allows one. Documented in [Known limits](docs/SECURITY_MODEL.md#known-limits) |
| G3 | The job holding both keys runs harden-runner with `egress-policy: audit`, so a compromised npm package could send the Anthropic key out | Gate reviewer | Residual risk R5. FIXED: blocked, proven on live run 47357990047 |
| G4 | A re-run of a gate run from before a pin upgrade uses the older gate | Gate reviewer | Needs write access. Documented in [Known limits](docs/SECURITY_MODEL.md#known-limits) |
| N1 | Envelope JSON with `NaN` accepted by jq | Codex review | Not a bug: the envelope is written by the CLI, not by the model or the PR |

## Residual risks for review

- **R1. Low tier trusts the model.** A diff the rules rate low merges with 0 humans if the model says low and PASS. Prompt injection can push the model there. Documented product design. Unchanged.
- **R2. The eval and the gate ran different CLI versions** (2.1.330 against the pinned 2.1.317). Unchanged.
- **R3. An AI reason can quote a secret that is in the diff.** FIXED in v1.3.2 (PR 29): `gate.py` redacts the displayed AI reason and the cache marker with the policy's `secret_patterns` plus a fallback for long opaque tokens (32+ characters). The prompt and the rating are unchanged, so the eval evidence stands. Limit: a short or unusual secret can still slip through.
- **R5. Egress is audited, not blocked, in the gate job.** FIXED and proven live: the gate job runs `egress-policy: block` with `allowed-endpoints` `api.anthropic.com:443 api.github.com:443 github.com:443 registry.npmjs.org:443`, the endpoints harden-runner logged on live run 46912944774 (which installed Claude Code and called the model). That run's only other call, Claude Code telemetry to `http-intake.logs.us5.datadoghq.com`, is turned off with `CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1` in the AI step; the prompt, model, flags and `ai_rate.sh` are unchanged. `test_gate_job_blocks_egress_to_the_allow_list` pins the list. Live proof 2026-12-04: fixture PR 70 with the caller pinned to 207949c; gate run https://github.com/DustyStudy/factory-test-target/actions/runs/47357990047 passed, and harden-runner logged calls only to the four endpoints (claude to api.anthropic.com, no telemetry call) and blocked none. The `ci.yml` jobs hold no secrets and stay on `egress-policy: audit`.
- **R4. Code-owner approval is not proven to hold a security-owned change** ([Known limits](docs/SECURITY_MODEL.md#known-limits), PR #47). Needs a second maintainer.

## Checks that used mocks

Unit tests use a stand-in `claude` (tests/test_ai_rate.py, tests/test_eval_ai_rating.py) and a mocked `gh_api` (tests/test_gate.py). No live App, key, or paid model call was used for this checklist.

## Verification runs

| When | Commit | Where | Result |
|---|---|---|---|
| Baseline | `5ba3c4f` | ubuntu:24.04 container, fresh clone, script mirroring ci.yml lint and test jobs | 111 tests OK; shellcheck, ruff, py_compile, zizmor (offline, 0 findings), eval `--dry-run` all clean |
| Release candidate | `bc68273` | ubuntu:24.04 container, fresh clone of `release/v1.3.0`, same script | 115 tests OK; shellcheck, ruff, py_compile, zizmor (offline, 0 findings), eval `--dry-run` all clean |
| Live | `6bd379c` | factory-test-target, real App and Anthropic key, CLI 2.1.317 | Low, medium and high verdicts as expected (row 11) |

## Review

- Codex (gpt-6.2-astra, read-only) reviewed `risk.py`, `ai_rate.sh`, the policy and the prompt at `5ba3c4f`. Accepted: B1, B2, B3. Rejected: N1 (no attacker path). Its finding that an AI reason can quote a secret is kept as R3, not fixed.
- An independent reviewer read `gate.py` and the workflows at `5ba3c4f`: no way to get a success that should not be posted. Findings G1 to G4.
- A second independent reviewer read the integrated diff `5ba3c4f..bc68273`: no regressions. It restored the old scripts and confirmed that all three new tests fail on them.
