# Release checklist: v1.3.0

Release branch: `release/v1.3.0`. Baseline: `main` at `5ba3c4f` (v1.2.0 plus the docs-only #23 and #24). The v1.2.0 checklist is in git at tag `v1.2.0`.

## Scope and assumptions

- The product is the reusable workflow `.github/workflows/pr-gate.yml` plus `scripts/`, `policy/`, `prompts/` and the two example workflows. A release is a git tag whose full SHA target repos pin in `examples/caller.yml`.
- This release fixes the bugs found in a security review of the v1.2.0 gate code (2026-12-01) and ships the docs merged since v1.2.0. No new features.
- No issues, pull requests, Dependabot alerts or code-scanning alerts were open on 2026-12-01.
- Supported environment: GitHub-hosted `ubuntu-latest` runners (bash, coreutils, jq, python3, gh, node/npm), Claude Code CLI 2.1.317. Local verification runs in an `ubuntu:24.04` container from a fresh clone (the Windows host is not a supported environment).
- Live checks need the App key, the Anthropic key and the fixture repo `DustyStudy/factory-test-target`; several need a second GitHub account. None were run for this checklist.

## Criteria

Status: PASS, FIXED (failing at the baseline, fixed here), OPEN (needs a live run, an approval, or a decision).

| # | Criterion (expected behaviour) | Status | Evidence or blocker |
|---|---|---|---|
| 1 | Unit tests pass: `python3 -m unittest discover -s tests` | PENDING | Baseline: 111 OK at `5ba3c4f` (ubuntu:24.04, Python 3.12.3, jq 1.7) |
| 2 | Lint: ruff 0.16.9 (hash-pinned), `py_compile`, shellcheck `--severity=style` | PENDING | Baseline clean at `5ba3c4f` (shellcheck 0.9.0) |
| 3 | Workflow security: zizmor 1.30.1 `--min-severity medium` over `.github` and both examples | PENDING | Baseline 0 findings offline at `5ba3c4f`; CI runs the online audit |
| 4 | Secret scan (gitleaks, full history), Trivy fs scan, CodeQL | PENDING (CI) | Green on `main` at `5ba3c4f` |
| 5 | Files whose names differ only by invalid UTF-8 bytes count as distinct files (size tier, test-shrink check) | PENDING | Bug B1 |
| 6 | A test renamed and shrunk rates high whatever the runner's `diff.renames` setting | PENDING | Bug B2 |
| 7 | A hung Claude CLI ends in an AI rating of high and `CHANGES` within the timeout, not a job timeout | PENDING | Bug B3 |
| 8 | Security review of gate.py and the workflows | PENDING | Independent reviewer |
| 9 | The upgrade needs no change in the target repo beyond the pinned SHA | PENDING | |
| 10 | README, SPEC and the checklist match the code | PENDING | |
| 11 | Live: the release candidate posts the expected verdict for low, medium and high on the fixture | OPEN | Needs the App and the Anthropic key on the fixture, and the owner's go to move its pin |
| 12 | Live, carried over: medium passes with 1 approval, high with 2; Require review from Code Owners holds a security-owned change (T1 to T5 in `docs/SECOND_MAINTAINER_TEST_PLAN.md`) | OPEN | Needs a second (and for high, third) GitHub account |
| 13 | Live, carried over: non-default base, fork PR, shared head commit, cancelled or failed run, retarget, revoked approval, App outage or rotated key, Dependabot PR, submodule bump, policy-change re-rate, schema retry | OPEN | Unit-tested; needs live runs |
| 14 | v1.3.0 tag and release | OPEN | Needs the owner's go to merge to `main` and publish |

## Bugs and vulnerabilities

| ID | Finding | Source | Status |
|---|---|---|---|
| B1 | `risk.py` decoded paths with UTF-8 `replace`, so distinct invalid-UTF-8 names collapsed into one: eleven files could rate low as one file | Codex review | PENDING |
| B2 | `risk.py` passed `-M` to the raw diff but not the patch diff; with `diff.renames=false` a renamed, shrunk test missed its high floor | Codex review | PENDING |
| B3 | `ai_rate.sh` had no CLI timeout; a hang ran into the 15-minute job timeout instead of the fail-closed fallback (SPEC rule 3) | Codex review | PENDING |
| N1 | Envelope JSON with `NaN` accepted by jq | Codex review | Not a bug: the envelope is written by the CLI, not by the model or the PR |

## Residual risks for review

- **R1. Low tier trusts the model.** A diff the rules rate low merges with 0 humans if the model says low and PASS. Prompt injection can push the model there. Documented product design. Unchanged.
- **R2. The eval and the gate ran different CLI versions** (2.1.330 against the pinned 2.1.317). Unchanged.
- **R3. An AI reason can quote a secret that is in the diff.** The reason is free text and is shown in the check run. The secret is already in the PR's diff, which has the same readers, and the rules report secrets by file and line only. Removing free-text reasons or changing the prompt would void the eval evidence; left for the owner to decide.
- **R4. Code-owner approval is not proven to hold a security-owned change** (README "Known limits", PR #47). Needs a second maintainer.

## Checks that used mocks

Unit tests use a stand-in `claude` (tests/test_ai_rate.py, tests/test_eval_ai_rating.py) and a mocked `gh_api` (tests/test_gate.py). No live App, key, or paid model call was used for this checklist.

## Verification runs

| When | Commit | Where | Result |
|---|---|---|---|
| Baseline | `5ba3c4f` | ubuntu:24.04 container, fresh clone, script mirroring ci.yml lint and test jobs | 111 tests OK; shellcheck, ruff, py_compile, zizmor (offline, 0 findings), eval `--dry-run` all clean |
