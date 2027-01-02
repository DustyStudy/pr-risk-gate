# Design, security model and known limits

This page describes the default, with `ai_approves` off. What changes when you turn it on is in [Claude as the approver](AI_APPROVALS.md). The exact rules the code follows are in [SPEC.md](../SPEC.md).

- [How a pull request is rated](#how-a-pull-request-is-rated)
- [Design](#design)
- [Security model](#security-model)
- [Known limits](#known-limits)

## How a pull request is rated

| Risk tier | Approvals the gate requires | Typical change or additional requirement |
|---|---:|---|
| Low | 0 | Small changes such as a typo or lint fix |
| Medium | 1 | Most changes |
| High | 2 | Workflows, code that CI or dev tooling runs (`Makefile`, local `action.yml`, `conftest.py`, `build.rs`, `setup.py`, `.pre-commit-config.yaml`, `.devcontainer/`, `.claude/`, package-manager config, some lockfiles), infrastructure, auth. Requires CODEOWNERS sign-off on security-owned paths |

Every tier requires an AI review verdict of PASS, with one exception: a [new major version](AI_APPROVALS.md#major-versions) of a dependency, where a person's approval settles it. The review is one Claude call per PR, with no built-in tools (no file, shell or network access), that judges correctness and security as well as risk.

**The gate is not the approval on security-owned changes. GitHub's own rule is.** Keep "Require review from Code Owners" on, and in CODEOWNERS give every security-owned path owners who are not the PR's only author: a team of at least two people with write access. GitHub enforces that approval, and a human gives it, whatever the AI verdict and the rules say. The verdict and the rules decide how much more review to ask for. They are never the approval itself.

The ruleset's native "required approving reviews" stays at **0**, so a low-risk PR on unowned paths can still merge without a human; the gate adds the count for medium and high. That is safe only if GitHub enforces the code-owner rule while the count is 0, and this is **not verified**: on the test repo a security-owned change merged with no review ([PR #47](https://github.com/DustyStudy/factory-test-target/pull/47)), with a count of 0 and an author who was the only code owner. Test T1 in [SECOND_MAINTAINER_TEST_PLAN.md](SECOND_MAINTAINER_TEST_PLAN.md) separates the two causes. If it shows the rule is not enforced at 0, set the native count to **1** and accept that a low-risk PR then needs a human too.

The rating comes from two sources, and the higher one wins:

1. **Deterministic rules** (`policy/policy.json`): path rules for CI, code that CI or dev tooling runs outside `.github/`, scripts that workflows call, infrastructure, auth, crypto, IAM, git plumbing and dependencies; diff size; deleted or shrunk tests; and a scan of added lines for secrets.
2. **Claude**, with no built-in tools, reading the diff once. It can only raise the rating.

A dedicated GitHub App posts the `pr-risk-gate` check. The branch ruleset requires a result from that App.

## Design

```
pull_request_target / pull_request_review  ->  pr-trigger workflow (base-branch file, no secrets, no code)
                                                  |
                                                  v  workflow_run (runs the DEFAULT branch's caller)
                                           gate job, in environment pr-risk-gate  ->  rate, count approvals, post check as the App
```

- The `pr-trigger` workflow runs the default branch's copy of its file, for PR events, because it uses `pull_request_target`. It has no secrets and runs no code. It exists only to fire the `workflow_run` caller.
- The App key and the Anthropic key live in a **GitHub environment**, `pr-risk-gate`. Its deployment branch rule allows only the default branch. A PR or branch job cannot read them, and neither can a workflow from a branch that is not the default branch.
- The gate reads the PR, rates the diff at the head commit, counts approvals and posts the check.
- A PR into any branch other than the default branch fails its check.
- The rating is cached per PR, head commit and merge base. Review events reuse it, so an approval cannot change the rating. When the gate runs again and the merge base has moved, it rates afresh. A moving default branch does not start a run by itself, so require up-to-date branches ([Setup](SETUP.md) step 6).
- **Scripts that workflows call are a list you keep.** The `Script that a workflow runs` path rule rates `ci/`, `.ci/` and `scripts/ci/` high. The gate reads its policy from the pinned gate commit, so to list your own scripts (a `tools/release.sh` your workflow runs, say), add their globs to that rule in your fork of the gate and pin the fork.

## Security model

- **The App is the trusted source.** The branch ruleset pins the required check to the App, and the cache accepts check runs only from that App ID.
- **GitHub enforces the security approval, not the gate.** On security-owned paths the control is GitHub's "Require review from Code Owners". The gate's count comes on top and is not a code-owner check: it counts any person with write access.
- **The keys are only in the environment.** Repository secrets with the same names must not exist, or a branch workflow could read them. See [Setup](SETUP.md).
- **PR code never runs in a trusted job.** The trigger job has no checkout, and the gate checks out the PR only to read git objects.
- **The AI can only raise risk.** Final risk is the higher of the rule result and the AI result. An AI error, timeout, oversized diff, or a reply that does not match the rating schema counts as high.
- **Prompt injection is contained, not solved.** The diff is untrusted. The model has no built-in tools (no file, shell or network access) and runs with `--bare`; the only tool is the CLI's StructuredOutput, which carries the schema-checked reply. Only a reply the CLI validated against a fixed JSON schema is read. A hostile diff can at most make the model say "low" and "PASS", and the rules still apply. On a diff the rules also rate low, that means a merge with no human: the low tier trusts the model and the rules together.
- **Approvals count only from people with write access.** An approval counts only if it is the reviewer's latest submitted review, is on the current head commit, is not from the PR author, the head commit's author or committer, or whoever pushed the head commit, is not from a bot, and comes from a user whose repository permission is admin, maintain or write.
- **A reply in a review thread counts as a new review.** GitHub records a comment reply as a COMMENTED review, so a reviewer who approves and then replies "thanks" loses the approval until they approve again. This is stricter than GitHub's own branch protection, on purpose.
- **Fail closed.** A rule error posts a failing check. A missing API key rates the PR high.
- **A bot's push needs one more approval.** Any writer can push code through a workflow token or another App and then approve it; the activity log names only the bot. (A deploy key or a personal token is logged as a person: [Known limits](#known-limits).) When a bot other than Dependabot pushed the head commit, medium needs 2 approvals and high 3. If a person pushes last, the normal count applies.
- **The rated diff must be what a merge lands.** A PR with several merge bases, a conflict, or an edit that git would carry to a renamed file fails until the default branch is merged into it.
- **Same-repository PRs only, into the default branch only.** Fork PRs are refused, and so are PRs into other branches and runs with no PR attached, unless their commit is already merged.
- **A commit that heads more than one open PR is refused.** Otherwise one PR's approvals could satisfy another PR on the same commit.
- **Cancellation still posts a failure**, when the job's steps were already running. [Known limits](#known-limits) lists the ways to kill a run that do not.

## Known limits

- **A killed run leaves the earlier result standing.** A writer who force-cancels a gate run, or cancels it while it is still queued, stops the step that posts the failure, and so does a lost runner. The same happens when a writer disables the trigger or the gate workflow, so that no run starts, or when another workflow in the repository uses the concurrency group `pr-risk-gate-<head SHA>` and displaces a gate run that is still queued. A success that the commit already had then stands, although a reviewer has since dismissed an approval or asked for changes. New commits are not affected.
- **An old commit keeps its result.** If the PR branch is moved back to a commit that passed, that success counts again until the new gate run posts. A push made with a workflow's own token may start no run at all.
- **Someone who wrote part of a PR can approve it when another person pushed last.** Only the author and pusher of the head commit are excluded, as in GitHub's own last-push rule. Read who pushed the earlier commits before you count on one approval.
- **A push with a deploy key or someone's personal token counts as that person's.** GitHub logs a deploy key as the admin who added it. A writer who can use such a key from a workflow can push code and then approve it at the normal count. Do not keep one as a repository secret ([Setup](SETUP.md) step 3).
- **A Dependabot push of several commits at once gets the ordinary prompt.** The activity log names only the last one, and the gate wants Dependabot's push for each. This is stricter, never looser.
- **A stacked PR can undo code that nobody was shown.** If the default branch is fast-forwarded to a commit inside an open PR (a direct push, not the merge button), that PR counts as up to date and keeps its old result, although it may undo that commit's code. The rules catch this for protected files, whole test files and submodules, not for ordinary code or part of a test. Block direct pushes to the default branch.
- **The test and secret rules are heuristics.** They do not see a test disabled with a skip marker, a block comment or `assert True`, nor an unquoted secret (`PASSWORD=...` in a `.env` file). The AI review reads those lines.
- **The size and path rules go by line counts and names.** Code packed on one long line counts as one line. A file moved without a change of type (`docs/run.py` to `src/run.py`) is rated by its two paths, and the diff does not show its content. A name that is protected only through two symlinks in a row is not seen, and a test deleted behind a symlink (`tests -> checks`) is not counted as a deleted test. A UTF-16 source file with a letter that holds the byte 0x0D (such as U+010D) rates high, as if it held a hidden carriage return. The AI review is the only check there.
- **Partly tested.** The main path runs live on the test repo (see [Test status](TEST_STATUS.md)). Review-triggered runs are confirmed for a bot's comment review only, not for an approval. Not yet confirmed: everything listed as not tested there.
- **The code-owner rule is not proven to hold at a required count of 0.** [PR #47](https://github.com/DustyStudy/factory-test-target/pull/47) changed `docs/security/` and merged with no review under the solo test ruleset (0 required approvals, Require review from Code Owners). Its author was the only code owner and the only collaborator, and the gate rated it low. Whether the single owner or the zero count let it through is not known (test T1 in [SECOND_MAINTAINER_TEST_PLAN.md](SECOND_MAINTAINER_TEST_PLAN.md)). Until that test has run with a second maintainer, do not rely on this setup to hold a security-owned change for a human. A solo maintainer cannot meet the code-owner requirement at all.
- **A PR can edit its own review trigger.** `pull_request_review` runs the PR's copy of the trigger file, and there is no `pull_request_review_target`. A PR that removes that trigger keeps its earlier check result until its next push, even if an approval is dismissed; [Setup](SETUP.md) step 6 makes GitHub's own stale-approval dismissal and code-owner rule the backstop. CODEOWNERS on `.github/workflows/` and "Require review from Code Owners" on the ruleset make that edit visible and are meant to require security approval before merge. With one maintainer who is both the PR author and the only code owner, GitHub did not enforce that in a live test (see [Test status](TEST_STATUS.md)).
- **A failed mint leaves the earlier result standing.** If the App token cannot be minted (App outage, rotated key, wrong App ID), no failing check can be posted, and an older success on the SHA stays. The gate cannot invalidate it: only the App can write the App-pinned check. Confirmed live with a wrong App ID (see [Test status](TEST_STATUS.md)). A commit pushed during the failure gets no check, so a ruleset that requires the check blocks it. What limits the damage is GitHub's own code-owner approval: a stale gate success cannot by itself merge a change on a security-owned path (not yet confirmed live: test T5 in [SECOND_MAINTAINER_TEST_PLAN.md](SECOND_MAINTAINER_TEST_PLAN.md)). On unowned paths nothing else holds the PR, so watch for `pr-risk-gate` runs that fail at the mint step. Two fallbacks were considered and rejected: converting the PR to a draft with the job's token (reported to need `contents: write`, not confirmed), and closing the PR (Dependabot reads a closed PR as "ignore this version").
- **The pusher comes from the repository activity log.** The gate excludes whoever moved the PR branch to the head commit (`repos/R/activity`), since commit author and committer are set by the pusher. If no activity entry names the push (lookup error, or the log lags just after a push), no approval counts: medium and high fail until the next review event re-runs the gate, and low is unaffected.
- **Repository administrators are trusted.** They can change the environment and its protection rules. Rotate the App key in GitHub and in the environment if it leaks.
- **Workflows that run in the trusted context stay trusted.** Protect the default branch: changes to the trigger, the caller or the gate must go through reviewed merges.
- **A failed registry lookup sticks to the commit.** If PyPI or npm does not answer, Claude rates the PR with the ordinary prompt and that rating is cached. Push, or bring the branch up to date, for a new one.
- **Rating re-rolls.** A rating stays with the PR, head commit, merge base and gate version. A new or amended commit, or a new PR on the same commit, gets a fresh one. So does a run after a Claude call that gave no answer. Each new attempt can cost up to the $0.25 budget. The deterministic floor still applies.
- **Dependabot PRs.** GitHub documents that a `workflow_run` workflow can read secrets even when the run that triggered it could not, and live Dependabot PRs confirm it ([Test status](TEST_STATUS.md)). If the gate cannot read the App key, it fails at the mint step, which is fail-closed.
- **An outsider can fail the check on a shared commit.** The trigger runs for fork PRs so that they get a failing check. Anyone can open a fork PR whose head is the same commit as an open same-repository PR; the gate then posts a failure on that commit, and the shared-commit rule keeps failing it while the fork PR is open. This blocks a merge but never allows one. Close the fork PR, then re-run the PR's `pr-trigger` run.
- **A re-run of a run from v1.6.0 or older uses that gate version and its `ai_approves`.** GitHub re-runs a workflow run at the commit it first ran on, so a writer who re-runs one gets the older gate's verdict on an unchanged head commit. Later versions refuse a re-run once the caller on the default branch has changed: re-run the PR's `pr-trigger` run instead, which starts a new gate run with the current caller.
- **Public repos need an Actions event policy for `pull_request_target`.** Since 2026-12-02 GitHub blocks that event on public repositories by default, so `pr-trigger` fails at startup and the gate never runs; a ruleset that requires the check then blocks every PR. Add a repository Actions policy (Settings, Actions, Policies) with a "Restrict events" rule that allows `pull_request_target` and every other event your workflows use, because the list is an allow-list.
- **Egress from the gate job is blocked** (proven on a live run, 2026-12-04; `pypi.org` was added in v1.5.0). harden-runner blocks every endpoint except `api.anthropic.com`, `api.github.com`, `github.com`, `pypi.org` and `registry.npmjs.org` (port 443), and the AI step turns off Claude Code's telemetry (`CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC`). A gate run that needs another endpoint, for example after a Claude Code pin change, fails closed. The CI jobs in `ci.yml` hold no secrets and stay on audit.
- **AI reasons are redacted, not filtered.** The gate replaces matches of the policy's secret patterns and any 32+ character opaque token in the AI reason with `[redacted]` in the check run and its cache marker, so a short or unusual secret quoted by the model can still show.
- **Environments need a plan.** Environments with branch rules on private repos require a paid GitHub plan.
- **Gate repo visibility.** The caller checks this repo out with the default token, so this repo must be public, the same as issue-factory.
