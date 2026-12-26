# pr-risk-gate

[![OpenSSF Scorecard](https://api.scorecard.dev/projects/github.com/DustyStudy/pr-risk-gate/badge)](https://scorecard.dev/viewer/?uri=github.com/DustyStudy/pr-risk-gate)

A merge gate that rates each pull request's risk and decides how much extra human review it needs. It can only add review requirements, never remove one. An opt-in setting, `ai_approves`, changes that: Claude's PASS then replaces the human approvals up to a tier you choose ([Claude as the approver](#claude-as-the-approver-opt-in)). The rest of this README describes the default, with the setting off.

How it works, in a 110-second film (narrated):

https://github.com/user-attachments/assets/007e48a9-c78d-47df-97e6-16d77bbdad9a

<details>
<summary>Transcript</summary>

Every pull request wants the same thing. To get into main. And they arrive faster than anyone can review them closely.

These two look alike. One fixes a typo. The other edits the workflow that ships your releases. Same quick look. Same green tick. And now, your release job runs whatever a stranger pushes. With write access to your repository.

Not every change weighs the same. So, weigh them. PR Risk Gate stands in front of main. It rates each pull request's risk, and decides how many people have to approve it.

First, fixed rules. They check which files it touches. How big it is. Whether tests were deleted, or cut. And whether a new line looks like a secret. Then, Claude reads the diff. Once. With no files, no shell, and no network. The higher rating wins. So Claude can raise the risk, but never lower it.

Low risk needs no human approval. Medium needs one. High needs two. And if security owns the file, it also needs a code owner's sign-off.

Claude has to pass the change itself, too. Remember this one? Claude asks for changes, so the check fails. Even with two approvals. An error, or a timeout, fails it too. Fix it, push again, and it gets a fresh review. Now, it's through.

Your own GitHub App posts the result. The branch ruleset accepts it from nowhere else.

If you choose, Claude's pass can replace human approvals, up to a tier you set. It's off by default. And Claude never merges.

The gate adds review. It doesn't replace GitHub's code owner rule. So keep that switched on. PR Risk Gate. Free, and open source.

The film shows v1.6.0 with the default settings, except the part on `ai_approves`. The pull requests are examples. Their rule ratings, approval counts and check messages come from running this repo's `scripts/risk.py` and `scripts/gate.py`. Claude's verdicts are taken from [Test status](#test-status) and the [eval](docs/AI_RATING_EVAL.md), except for the fixed release workflow, which is an illustration. The code owner sign-off is GitHub's own rule; see [Known limits](#known-limits) for what is not verified about it.

</details>

| Risk tier | Approvals the gate requires | Typical change or additional requirement |
|---|---:|---|
| Low | 0 | Small changes such as a typo or lint fix |
| Medium | 1 | Most changes |
| High | 2 | Workflows, code that CI or dev tooling runs (`Makefile`, local `action.yml`, `conftest.py`, `build.rs`, `setup.py`, `.pre-commit-config.yaml`, `.devcontainer/`, `.claude/`, package-manager config, some lockfiles), infrastructure, auth. Requires CODEOWNERS sign-off on security-owned paths |

Every tier requires an AI review verdict of PASS, with one exception: a [new major version](#major-versions) of a dependency, where a person's approval settles it. The review is one Claude call per PR, with no built-in tools (no file, shell or network access), that judges correctness and security as well as risk.

**The gate is not the approval on security-owned changes. GitHub's own rule is.** Keep "Require review from Code Owners" on, and in CODEOWNERS give every security-owned path owners who are not the PR's only author: a team of at least two people with write access. GitHub enforces that approval, and a human gives it, whatever the AI verdict and the rules say. The verdict and the rules decide how much more review to ask for. They are never the approval itself.

The ruleset's native "required approving reviews" stays at **0**, so a low-risk PR on unowned paths can still merge without a human; the gate adds the count for medium and high. That is safe only if GitHub enforces the code-owner rule while the count is 0, and this is **not verified**: on the test repo a security-owned change merged with no review ([PR #47](https://github.com/DustyStudy/factory-test-target/pull/47)), with a count of 0 and an author who was the only code owner. Test T1 in [docs/SECOND_MAINTAINER_TEST_PLAN.md](docs/SECOND_MAINTAINER_TEST_PLAN.md) separates the two causes. If it shows the rule is not enforced at 0, set the native count to **1** and accept that a low-risk PR then needs a human too.

The rating comes from two sources, and the higher one wins:

1. **Deterministic rules** (`policy/policy.json`): path rules for CI, code that CI or dev tooling runs outside `.github/`, scripts that workflows call, infrastructure, auth, crypto, IAM, git plumbing and dependencies; diff size; deleted or shrunk tests; and a scan of added lines for secrets.
2. **Claude**, with no built-in tools, reading the diff once. It can only raise the rating.

A dedicated GitHub App posts the `pr-risk-gate` check. The branch ruleset requires a result from that App.

## Claude as the approver (opt-in)

Set `ai_approves` in the caller to the highest tier Claude may approve without a human:

| `ai_approves` | Low | Medium | High |
|---|---|---|---|
| `none` (default) | no human needed | 1 human | 2 humans |
| `low` | Claude | 1 human | 2 humans |
| `medium` | Claude | Claude | 2 humans |
| `high` | Claude | Claude | Claude |

On a PASS at or below that tier, the gate asks for no human approval and the App posts an approving review on the head commit. Claude never merges: a person does, unless you turn on auto-merge.

Claude does not approve, and the human count applies, when:

- the verdict is `CHANGES`, which includes every AI error, timeout and diff over 60,000 bytes. This fails the check whoever approves;
- the verdict is `MAJOR`: a person has to approve, see [Major versions](#major-versions);
- the rules found a possible secret in an added line, a changed submodule or Git LFS pointer, or a change that the PR undoes again: Claude cannot see that content;
- a person with write access has requested changes and has not since approved. A dismissed review counts the same, because the PR author can dismiss one; so does an approval that GitHub dismissed on a push, until that person approves again;
- Claude's approval of this commit was dismissed, by a person or by GitHub. It approves again only after a new push.

The human count for low risk is 0, so on a low-risk PR the last two only withhold Claude's review: the check still passes. The gate does not withdraw a review Claude already posted; at medium and high risk the check then fails until people approve.

What you accept by turning it on:

- **One model call that sees only the diff becomes the approval.** It does not see the rest of the repository or run anything. A bug it misses, or a prompt injection that makes it say PASS, passes the gate with no human review. With `high` that includes workflows, IAM and infrastructure. Use `high` only where the person who merges reads the change. With more than one maintainer, use `medium` or lower.
- **Your CI checks must be required in the ruleset**, or a PR whose tests fail can still merge.
- **`pr-risk-gate` must be a required check, and stale approvals must be dismissed on push.** Claude's review alone is not enough: it stays on the PR if the same commit later rates worse, and then only the failing check blocks the merge. The same holds for a PR retargeted to another branch, so set both rules on every branch that requires approvals.

Setup: give the App **Pull requests: read and write**, accept the new permission on its installation, then set `ai_approves` in the caller. Without the permission the mint step fails and no check is posted.

**GitHub does not count the App's review toward a ruleset's required approvals.** On a live test (2026-12-24, the App with Contents read) a PR with the App's approval and every check green stayed at `REVIEW_REQUIRED`. So leave the native count at 0 and let the required `pr-risk-gate` check hold the merge. The review event the App fires runs the gate once more, and it stops there. An App's review is not a code-owner approval, so "Require review from Code Owners" still needs a person.

### Dependabot PRs

A diff cannot show that a new hash or commit SHA is genuine, so on the ordinary prompt Claude refused most routine Dependabot bumps. When Dependabot opened the PR, and wrote, signed and pushed every commit in it, the gate adds `prompts/dependabot.md`: Claude then accepts that those values come from Dependabot and looks for what a bump can break. It answers `MAJOR` on a new major version ([below](#major-versions)), and `CHANGES` on a broken or loosened constraint, a lost platform pin, a changed source, or any edit that is not a dependency change. It still rates a dependency change `high`, so only `ai_approves: high` lets Claude approve these PRs. One commit by anyone else puts the PR back on the ordinary prompt. A merge of the default branch, as GitHub's "Update branch" button makes, does not: the gate repeats the merge with git and accepts it only if the files come out identical, so an edit or a settled conflict inside the merge counts as someone's commit.

This trusts Dependabot and the registry, not the new version's code, which nobody has read. Set a `cooldown` in `dependabot.yml` so a hijacked release has time to be found (security updates skip it), and require CI.

### Bumps made by hand

For any other PR, the gate looks up the package hashes it adds (`scripts/hashes.py`): the `--hash=sha256:` pins in pip requirements files on PyPI, and the `integrity` values in npm lock files (`lockfileVersion` 3) on npm. Only if every one is published for exactly that package and version, and not yanked, it adds `prompts/hashes.md`, which tells Claude so. One hash, pin or entry that the gate cannot check leaves the ordinary prompt. Not covered: other lock files (uv, Poetry, Yarn, pnpm), private registries, action SHAs and container digests. A changed script or doc that mentions `--hash` or a `sha256:` value cannot be checked either.

This proves that a hash is the registry's, not that the release is safe. The lookup sends the names and versions of newly pinned packages to pypi.org and registry.npmjs.org, which matters if a private repo pins packages with confidential names.

### Major versions

A new major version (for a 0.x package, a new minor one) can break things that only its release notes say. On a bump that the gate vouches for, by either of the two ways above, Claude answers `MAJOR` when that is the only open point. Any other problem in the same PR still makes it `CHANGES`, which no approval clears.

`MAJOR` is never Claude's approval, and it always needs a person, also at low risk:

| `ai_approves` | People who must approve |
|---|---|
| covers the PR's tier | 1 |
| does not cover it, or is `none` | the tier's count, at least 1 (high: 2) |

One more is needed when a bot other than Dependabot pushed the head commit.

Read the release notes, then approve the PR on GitHub. The usual rules for an approval apply: write access, on the head commit, and not from the PR's author or from the person who pushed that commit. "Update branch" makes you the one who pushed it, so your own approval then does not count. To update a Dependabot PR, comment `@dependabot rebase`, wait for the new commit, then approve. Approve last: an approval counts only for the commit it was given on.

On any other PR `MAJOR` does not exist: Claude judges a major version bump there like any other change. On a bump made by hand, Claude is told to use it only for packages whose hashes the gate checked, and to answer `CHANGES` on a new major version of anything else, such as an action or a container image. The gate itself does not enforce that split.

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
- The rating is cached per PR, head commit and merge base. Review events reuse it, so an approval cannot change the rating. When the gate runs again and the merge base has moved, it rates afresh. A moving default branch does not start a run by itself, so require up-to-date branches (Setup step 6).
- **Scripts that workflows call are a list you keep.** The `Script that a workflow runs` path rule rates `ci/`, `.ci/` and `scripts/ci/` high. The gate reads its policy from the pinned gate commit, so to list your own scripts (a `tools/release.sh` your workflow runs, say), add their globs to that rule in your fork of the gate and pin the fork.

## Security model

- **The App is the trusted source.** The branch ruleset pins the required check to the App, and the cache accepts check runs only from that App ID.
- **GitHub enforces the security approval, not the gate.** On security-owned paths the control is GitHub's "Require review from Code Owners". The gate's count comes on top and is not a code-owner check: it counts any person with write access.
- **The keys are only in the environment.** Repository secrets with the same names must not exist, or a branch workflow could read them. Setup below.
- **PR code never runs in a trusted job.** The trigger job has no checkout, and the gate checks out the PR only to read git objects.
- **The AI can only raise risk.** Final risk is the higher of the rule result and the AI result. An AI error, timeout, oversized diff, or a reply that does not match the rating schema counts as high.
- **Prompt injection is contained, not solved.** The diff is untrusted. The model has no built-in tools (no file, shell or network access) and runs with `--bare`; the only tool is the CLI's StructuredOutput, which carries the schema-checked reply. Only a reply the CLI validated against a fixed JSON schema is read. A hostile diff can at most make the model say "low" and "PASS", and the rules still apply. On a diff the rules also rate low, that means a merge with no human: the low tier trusts the model and the rules together.
- **Approvals count only from people with write access.** An approval counts only if it is the reviewer's latest submitted review, is on the current head commit, is not from the PR author, the head commit's author or committer, or whoever pushed the head commit, is not from a bot, and comes from a user whose repository permission is admin, maintain or write.
- **A reply in a review thread counts as a new review.** GitHub records a comment reply as a COMMENTED review, so a reviewer who approves and then replies "thanks" loses the approval until they approve again. This is stricter than GitHub's own branch protection, on purpose.
- **Fail closed.** A rule error posts a failing check. A missing API key rates the PR high.
- **A bot's push needs one more approval.** Any writer can push code through a workflow token or another App and then approve it; the activity log names only the bot. (A deploy key or a personal token is logged as a person: Known limits.) When a bot other than Dependabot pushed the head commit, medium needs 2 approvals and high 3. If a person pushes last, the normal count applies.
- **The rated diff must be what a merge lands.** A PR with several merge bases, a conflict, or an edit that git would carry to a renamed file fails until the default branch is merged into it.
- **Same-repository PRs only, into the default branch only.** Fork PRs are refused, and so are PRs into other branches and runs with no PR attached, unless their commit is already merged.
- **A commit that heads more than one open PR is refused.** Otherwise one PR's approvals could satisfy another PR on the same commit.
- **Cancellation still posts a failure**, when the job's steps were already running. Known limits lists the ways to kill a run that do not.

## Known limits

- **A killed run leaves the earlier result standing.** A writer who force-cancels a gate run, or cancels it while it is still queued, stops the step that posts the failure, and so does a lost runner. A success that the commit already had then stands, although a reviewer has since dismissed an approval or asked for changes. New commits are not affected.
- **An old commit keeps its result.** If the PR branch is moved back to a commit that passed, that success counts again until the new gate run posts. A push made with a workflow's own token may start no run at all.
- **Someone who wrote part of a PR can approve it when another person pushed last.** Only the author and pusher of the head commit are excluded, as in GitHub's own last-push rule. Read who pushed the earlier commits before you count on one approval.
- **A push with a deploy key or someone's personal token counts as that person's.** GitHub logs a deploy key as the admin who added it. A writer who can use such a key from a workflow can push code and then approve it at the normal count. Do not keep one as a repository secret (Setup step 3).
- **A Dependabot push of several commits at once gets the ordinary prompt.** The activity log names only the last one, and the gate wants Dependabot's push for each. This is stricter, never looser.
- **A stacked PR can undo code that nobody was shown.** If the default branch is fast-forwarded to a commit inside an open PR (a direct push, not the merge button), that PR counts as up to date and keeps its old result, although it may undo that commit's code. The rules catch this for protected files, whole test files and submodules, not for ordinary code or part of a test. Block direct pushes to the default branch.
- **The test and secret rules are heuristics.** They do not see a test disabled with a skip marker, a block comment or `assert True`, nor an unquoted secret (`PASSWORD=...` in a `.env` file). The AI review reads those lines.
- **Partly tested.** The main path runs live on the test repo (see Test status). Review-triggered runs are confirmed for a bot's comment review only, not for an approval. Not yet confirmed: everything listed as not tested there.
- **A security-owned change has merged with zero reviews.** [PR #47](https://github.com/DustyStudy/factory-test-target/pull/47) changed `docs/security/` and merged with no review under the solo test ruleset (0 required approvals, Require review from Code Owners). Its author was the only code owner and the only collaborator, and the gate rated it low. Whether the single owner or the zero count let it through is not known (test T1 in [docs/SECOND_MAINTAINER_TEST_PLAN.md](docs/SECOND_MAINTAINER_TEST_PLAN.md)). Until that test has run with a second maintainer, do not rely on this setup to hold a security-owned change for a human. A solo maintainer cannot meet the code-owner requirement at all.
- **A PR can edit its own review trigger.** `pull_request_review` runs the PR's copy of the trigger file, and there is no `pull_request_review_target`. A PR that removes that trigger keeps its earlier check result until its next push, even if an approval is dismissed; Setup step 6 makes GitHub's own stale-approval dismissal and code-owner rule the backstop. CODEOWNERS on `.github/workflows/` and "Require review from Code Owners" on the ruleset make that edit visible and are meant to require security approval before merge. With one maintainer who is both the PR author and the only code owner, GitHub did not enforce that in a live test (see Test status).
- **A failed mint leaves the earlier result standing.** If the App token cannot be minted (App outage, rotated key, wrong App ID), no failing check can be posted, and an older success on the SHA stays. The gate cannot invalidate it: only the App can write the App-pinned check. Confirmed live with a wrong App ID (see Test status). A commit pushed during the failure gets no check, so a ruleset that requires the check blocks it. What limits the damage is GitHub's own code-owner approval: a stale gate success cannot by itself merge a change on a security-owned path (not yet confirmed live: test T5 in [docs/SECOND_MAINTAINER_TEST_PLAN.md](docs/SECOND_MAINTAINER_TEST_PLAN.md)). On unowned paths nothing else holds the PR, so watch for `pr-risk-gate` runs that fail at the mint step. Two fallbacks were considered and rejected: converting the PR to a draft with the job's token (reported to need `contents: write`, not confirmed), and closing the PR (Dependabot reads a closed PR as "ignore this version").
- **The pusher comes from the repository activity log.** The gate excludes whoever moved the PR branch to the head commit (`repos/R/activity`), since commit author and committer are set by the pusher. If no activity entry names the push (lookup error, or the log lags just after a push), no approval counts: medium and high fail until the next review event re-runs the gate, and low is unaffected.
- **Repository administrators are trusted.** They can change the environment and its protection rules. Rotate the App key in GitHub and in the environment if it leaks.
- **Workflows that run in the trusted context stay trusted.** Protect the default branch: changes to the trigger, the caller or the gate must go through reviewed merges.
- **The CLI version is not part of the rating fingerprint.** After a change to the Claude Code pin alone, cached ratings are reused until the PR's next push.
- **A failed registry lookup sticks to the commit.** If PyPI or npm does not answer, Claude rates the PR with the ordinary prompt and that rating is cached. Push, or bring the branch up to date, for a new one.
- **Rating re-rolls.** A marker-less failure as the newest App check forces a fresh AI rating. So does a Claude call that gave no answer, and each new attempt can cost up to the $0.25 budget. The deterministic floor still applies.
- **Dependabot PRs.** GitHub documents that a `workflow_run` workflow can read secrets even when the run that triggered it could not, and live Dependabot PRs confirm it (Test status). If the gate cannot read the App key, it fails at the mint step, which is fail-closed.
- **An outsider can fail the check on a shared commit.** The trigger runs for fork PRs so that they get a failing check. Anyone can open a fork PR whose head is the same commit as an open same-repository PR; the gate then posts a failure on that commit, and the shared-commit rule keeps failing it while the fork PR is open. This blocks a merge but never allows one. Close the fork PR and re-run the gate.
- **A re-run uses the gate version of the original run.** GitHub re-runs a workflow run at the commit it first ran on, so a writer who re-runs a gate run from before a pin upgrade gets the older gate's verdict on an unchanged head commit. Writers are trusted to start runs; a new push or review runs the current pin.
- **Public repos need an Actions event policy for `pull_request_target`.** Since 2026-12-02 GitHub blocks that event on public repositories by default, so `pr-trigger` fails at startup and the gate never runs; a ruleset that requires the check then blocks every PR. Add a repository Actions policy (Settings, Actions, Policies) with a "Restrict events" rule that allows `pull_request_target` and every other event your workflows use, because the list is an allow-list.
- **Egress from the gate job is blocked** (proven on a live run, 2026-12-04; `pypi.org` was added in v1.5.0). harden-runner blocks every endpoint except `api.anthropic.com`, `api.github.com`, `github.com`, `pypi.org` and `registry.npmjs.org` (port 443), and the AI step turns off Claude Code's telemetry (`CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC`). A gate run that needs another endpoint, for example after a Claude Code pin change, fails closed. The CI jobs in `ci.yml` hold no secrets and stay on audit.
- **AI reasons are redacted, not filtered.** The gate replaces matches of the policy's secret patterns and any 32+ character opaque token in the AI reason with `[redacted]` in the check run and its cache marker, so a short or unusual secret quoted by the model can still show.
- **Environments need a plan.** Environments with branch rules on private repos require a paid GitHub plan.
- **Gate repo visibility.** The caller checks this repo out with the default token, so this repo must be public, the same as issue-factory.

## Changes in v1.6.0

- **A person can clear a new major version.** Until now Claude answered `CHANGES` on every major version bump, and that fails the check whoever approves, so such a PR could only merge with the gate switched off. It now answers `MAJOR`, and the check passes once the people it needs have approved. See [Major versions](#major-versions). This loosens the gate: with `ai_approves: high`, one person's approval now passes a major bump that nothing passed before.

Upgrade: set the caller's pinned SHA to the release commit. The prompts changed, so expect one fresh AI rating per open PR. No setup, permission or secret changes.

## Changes in v1.5.0

- **"Update branch" keeps Dependabot's prompt.** The gate accepts a merge of the default branch on a Dependabot PR when git, repeating the merge, gets exactly the same files. See [Dependabot PRs](#dependabot-prs).
- **Package hashes are checked against PyPI and npm.** When every hash a PR adds is published for its release, Claude is told so and no longer refuses the PR because a diff cannot show it. See [Bumps made by hand](#bumps-made-by-hand).
- **No false failure on a merged PR.** Merging while the run started by Claude's own approval was still going left a red `pr-risk-gate` check on the merged commit. The gate now posts nothing once that commit is merged into the default branch, including when GitHub no longer attaches the merged PR to the run. A commit that also heads an open PR still gets its check, and a run that is cancelled around the merge can still leave a red one.

Upgrade: set the caller's pinned SHA to the release commit. The prompts changed, so expect one fresh AI rating per open PR. No setup, permission or secret changes. The gate job may now also reach `pypi.org`.

## Changes in v1.4.1

Security fixes from a review of v1.4.0 (2026-12-24). Each gap below was shown with a script before it was closed.

- **A bot's push needs one more approval.** A writer could push code with a workflow's token onto someone else's PR and approve it alone, because the log named only the bot.
- **A merge can no longer land what the gate did not rate.** In a repo with merge commits, a PR with two merge bases could show a one-line diff and still add a workflow. An edit to a file that the default branch had renamed was rated at its old path. The gate now repeats the merge with git and fails the check when it touches a file the diff does not show.
- **The gate rates against the default branch's current tip.** It used the PR's `base.sha`, which GitHub leaves behind when the branch moves, so a re-run could reuse an outdated rating. Setup now asks for up-to-date branches.
- **An open fork PR on the same commit is seen.** The list of PRs for a commit leaves out open fork PRs, so the shared-commit rule missed them.
- **More files that run code, define infrastructure or pin dependencies are rated.** Among them other CI systems, Git hooks, agent settings in any directory, build wrappers, OpenTofu files, Pipenv, PDM and NuGet files, and scanner settings.
- **Removed tests are found in more layouts** (`*.test.ts`, `__tests__/`, `_spec.rb`, `Tests/`, `FooTest.java`), when renamed so that they no longer run, and when replaced by blank or commented lines.
- **New high rules**: a symlink in place of a protected directory, a changed Git LFS pointer, hidden Unicode characters, and a protected file that the PR changes and then undoes, which its diff does not show.
- **Claude no longer approves what it cannot see**: a changed submodule or Git LFS pointer, or a change to a protected file, test or submodule that the PR undoes again. With `ai_approves: high` it could.
- **Code with bare carriage returns** no longer counts as one line.
- **More secret formats**: JSON and dictionary keys, `SECRET_KEY`, temporary AWS keys, PGP keys, and GitHub, Anthropic and Slack tokens.
- **The Dependabot prompt needs a Dependabot push for every commit**, not only for those the log mentions.
- **The example caller holds the App ID itself.** Any writer can edit a repository variable, and with a wrong ID the gate cannot replace an older success.

Upgrade: set the caller's pinned SHA to the release commit. Write the App ID into the caller in place of `vars.PR_RISK_APP_ID`, and turn on "Require branches to be up to date before merging". The policy changed, so expect one fresh AI rating per open PR. No permission or secret changes.

## Changes in v1.4.0

An opt-in approver, and fixes from a security review (2026-12-13).

- **Claude can be the approver, if you opt in.** The new workflow input `ai_approves` (default `none`, no change) lets a PASS replace the human approvals up to a tier, and the App then posts an approving review. See [Claude as the approver](#claude-as-the-approver-opt-in).
- **Dependabot PRs get their own prompt** (`prompts/dependabot.md`), with or without `ai_approves`, once the gate has checked that every commit is Dependabot's.
- **A Claude call that fails is no longer cached, and its API error is in the job log.** Before, a bad key or an outage stuck to the commit until the next push, and the log showed only `CLI exit 1`.
- **Code that CI or dev tooling runs rates high.** It sat outside `.github/` and rated low, so a small change could merge with no human. A new high rule covers `Makefile` and `*.mk`, `action.yml`/`action.yaml` in any directory (a local action), `.pre-commit-config.yaml`, `conftest.py`, `setup.py`, `setup.cfg`, `tox.ini`, `noxfile.py`, `build.rs`, the Gradle wrapper (`gradlew`, `gradle-wrapper.properties`), `.devcontainer/` and `.devcontainer.json`, `.vscode/tasks.json`, `.claude/`, `.npmrc`, `.yarnrc`, `.yarnrc.yml`, `bunfig.toml`, `pip.conf` and the lockfiles `uv.lock`, `bun.lock`, `bun.lockb` and `composer.lock`. A second high rule, `Script that a workflow runs`, is the list to extend with your own workflow scripts (Design).
- **The cached rating is bound to the merge base.** The marker now holds `base`, the merge base the rated diff started from, and the cache is used only when it still matches. `gate.py rating-cache get` and `gate.py run` take a required `--merge-base`, which the gate workflow computes.
- **Setup requires "Dismiss stale approvals" and code-owner review on `.github/workflows/`**, and says why: a PR that drops its review trigger stops review events from re-running the gate.
- **Claude agent baseline (repo tooling only; the gate, its policy and callers are unchanged).** `scripts/check.sh` runs the fast checks: `lint` (shellcheck, ruff, py_compile, no event interpolation in run blocks) and `test` (unit tests). CI's required `Lint (shellcheck, ruff, compile)` and `Unit tests` jobs call it, so their names stay the same. Ruff installs from the hash-pinned `requirements-dev.txt`. Gitleaks, zizmor and Trivy stay in CI only. A Stop hook in `.claude/settings.json` runs `check.sh` before Claude ends a turn in a cloud session and gives up after 3 failed tries. `REVIEW.md` sets what Claude's code review treats as Important here, and CODEOWNERS now also lists `scripts/ai_rate.sh`, `scripts/check.sh`, `tests/`, `.claude/`, `requirements-dev.txt` and `REVIEW.md`. Deny rules block Claude's Edit tool from changing the hook, the settings and `check.sh`; they are a guardrail only, because a shell command can still write those files, so CI is the gate.
- **Claude Code is installed from a hash-pinned lockfile.** The gate runs `npm ci --ignore-scripts` from `.github/claude-code/package-lock.json` (still 2.1.317), then the package's own installer. Dependabot proposes bumps. No setup or secret changes for callers.

Upgrade: set the caller's pinned SHA to the release commit. The policy changed and old markers have no `base`, so expect one fresh AI rating per open PR on its next gate run. No setup, permission or secret changes beyond the ruleset settings above.

## Changes in v1.3.2

Security fix for residual risk R3.

- **The AI reason is redacted in the check run.** `gate.py` replaces matches of the policy's `secret_patterns` and any opaque token of 32 or more characters with `[redacted]`, in the summary and in the cached-rating marker, so a secret the model quotes from the diff is not shown. A short or unusual secret can still show, and a full commit SHA in a reason is also hidden.

`risk.py`, `ai_rate.sh`, the policy, the prompt, the permissions, both example workflows and the Claude Code pin (2.1.317) are unchanged, so ratings and the eval evidence are as in v1.3.1. Ratings cached by v1.3.1 are reused and shown redacted. 117 unit tests pass.

## Changes in v1.3.1

Security hardening of the gate job (residual risk R5). The gate code in v1.3.1 is the same as at `207949c`, where the live test below ran; the release commit adds documentation only.

- **Egress from the gate job is blocked.** harden-runner moves from `egress-policy: audit` to `block` and allows only `api.anthropic.com`, `api.github.com`, `github.com` and `registry.npmjs.org` (port 443), so a compromised npm package can no longer send the Anthropic key or the App token anywhere else. The AI step sets `CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1`, which stops Claude Code's telemetry call. A test pins the list.
- **Known limits name the `pull_request_target` event policy** that public repositories need since 2026-12-02.

`risk.py`, `ai_rate.sh`, the policy, the prompt, the permissions, both example workflows and the Claude Code pin (2.1.317) are unchanged. Live on the fixture with the gate at `207949c` (2026-12-04): a docs PR rated low and passed, harden-runner logged calls only to the four allowed endpoints and blocked none ([run](https://github.com/DustyStudy/factory-test-target/actions/runs/47357990047)). 116 unit tests pass.

## Changes in v1.3.0

The gate code in v1.3.0 (`0523965`) is the same as at `6bd379c`, where the live tests below ran.

Bug fixes from a security review of the v1.2.0 gate code (2026-12-01), plus the documentation merged since v1.2.0. The workflows, their permissions, both example workflows and the Claude Code pin are unchanged.

- **Paths that differ only by invalid UTF-8 bytes now count separately.** `risk.py` decoded git output with replacement characters, so eleven such files counted as one and a medium-size change could rate low. It now decodes with `surrogateescape`.
- **A renamed and shrunk test rates high on every runner.** `risk.py` asked git for renames in its file list but not in its patch, so with `diff.renames=false` a test renamed within `tests/` and cut down missed its high floor. Both calls now pass `-M`.
- **A hung Claude CLI fails closed.** `ai_rate.sh` waited for the CLI without a limit, so a hang ran into the job's 15-minute timeout. The call now runs under `timeout` (`RISK_TIMEOUT`, default 300 seconds, then SIGKILL after 10 more), and a timeout rates the PR high and `CHANGES`.
- **GitHub-enforced code-owner approval is required on security-owned changes.** The AI verdict and the rules only add review; they are not the approval. Setup steps 5 and 6 ask for at least two owners per security-owned path and say when to raise the native count to 1.
- **Known limits name the gaps plainly**: a security-owned change that merged with zero reviews (PR #47), the stale success after a failed mint, and an outsider's fork PR that can fail a check on a shared commit.
- **A test plan for a second maintainer**: [docs/SECOND_MAINTAINER_TEST_PLAN.md](docs/SECOND_MAINTAINER_TEST_PLAN.md).

Upgrade: set the caller's pinned SHA to the release commit. `risk.py` and `ai_rate.sh` changed, so cached ratings are not reused: expect one fresh AI rating per open PR on its next gate run (a push, a review, or an edit of its title). No setup, permission or secret changes.

## Changes in v1.2.0

The gate code in v1.2.0 is the code at `a82dac3`, where the live tests below ran. Commits after it change documentation only.

- **The AI rating is schema-checked.** `ai_rate.sh` passes a strict JSON schema to the CLI (`--json-schema`) and reads the rating only from the CLI's validated `structured_output`. Before, it searched the model's free-text reply for JSON; Sonnet 5.5 sometimes ended that reply with a stray `,"`, which rated a harmless pull request high and `CHANGES` (3 of 147 calls in the eval). A reply that fails the schema still rates high.
- **A missing or empty prompt fails closed.** If `prompts/risk.md` cannot be read, or is empty, the PR rates high and the model is not called. Before, the call still ran, with an empty prompt.
- **Open PRs are re-rated on their next gate run.** The rating code changed, so cached ratings from v1.1.0 are not reused. Moving the caller's pin starts no run by itself: an open PR keeps its v1.1.0 result until its next push, review, reopening or edit. Expect one fresh AI rating per open PR.
- **A rating costs more.** The schema adds a second request per call. In a 32-call probe a call cost $0.0053 on average ($0.0035 with a warm prompt cache, $0.0071 with a cold one), against about $0.0021 in the eval before. The eval on the new script cost $0.005 per pull request, and the five live ratings cost $0.0051 to $0.0110 each. The $0.25 budget per call is unchanged. One 57,090-byte diff cost $0.072 live.
- **A hand-run eval of the AI rating was added.** `scripts/eval_ai_rating.py` runs the real `ai_rate.sh` on 49 synthetic pull requests. The gate workflow does not run it, and CI runs only its unit tests. On the schema-checked script Sonnet 5.5 met the eval's pass bar in three runs, with CLI 2.1.330, not the pinned 2.1.317. Results and limits: [docs/AI_RATING_EVAL.md](docs/AI_RATING_EVAL.md).
- **`scripts/json_field.py` is removed.** `ai_rate.sh` checks the reply with `jq` and no longer needs `python3`. `risk.py` and `gate.py` still do.

Upgrade: set the caller's pinned SHA to that release commit. Then trigger a run on each open PR (a push, a review, or an edit of its title), or its earlier result stands. No setup, permission or secret changes: the gate workflow's inputs, secrets and permissions, both example workflows and the Claude Code pin (2.1.317) are the same as in v1.1.0.

## Changes in v1.1.0

The gate code in v1.1.0 is the code at `f5387ac`, where the live tests below ran. Commits after it change documentation only.

- **Submodule pointer changes rate high.** A gitlink bump pulls in code the diff does not show. It used to rate low, and a `.gitmodules` `ignore = all` hid it from both the rules and the AI.
- **A test replaced by a symlink counts as a removed test** (high).
- **A rename counts as one changed file** for the size thresholds. Both of its paths still match the path rules.
- **The gate rates against the PR's current base**, read from the PR with the App token, not the base in the event. Re-running an old run after a retarget can no longer rate a smaller diff.
- **A gate upgrade re-rates open PRs.** The cached rating is bound to the policy it was made under. Expect one fresh AI rating per open PR after you move the caller's pin.

Upgrade: set the caller's pinned SHA to that release commit. No setup, permission or secret changes.

## Test status

Live-tested on the public [integration fixture](https://github.com/DustyStudy/factory-test-target) with the gate at the commits listed. Re-test after any change to the gate, the policy, or the caller.

| What | Result |
|---|---|
| v1.6.0: a new major version, live at `07a9184` with `ai_approves: high` (2026-12-25) | A Dependabot bump of pytest from 8 to 9 ([#91](https://github.com/DustyStudy/factory-test-target/pull/91)), refused by v1.5.0, got `MAJOR` and failed at 0 of 1 approvals. After the owner approved it on GitHub, the gate ran again by itself and passed at 1 of 1, with no review by the App. |
| v1.6.0: major versions bumped by hand, live at the release `c2c6d59` with `ai_approves: high` (2026-12-25) | A bump of packaging from 25 to 26 with PyPI's hashes ([#107](https://github.com/DustyStudy/factory-test-target/pull/107)) got `MAJOR` and failed at 0 of 1 approvals. The same bump in a PR that also added and removed a `Makefile`, which Claude may not approve ([#108](https://github.com/DustyStudy/factory-test-target/pull/108)), failed at 0 of 2. Neither was run to a pass: the owner wrote both, so their approval does not count. Not run live: a tier above the one `ai_approves` names. |
| v1.5.0 release candidate, live at `a21bb6c` with `ai_approves: high` (2026-12-25) | The build that includes v1.4.1. A pip bump made by hand ([#101](https://github.com/DustyStudy/factory-test-target/pull/101)) and a new npm lockfile ([#103](https://github.com/DustyStudy/factory-test-target/pull/103)) had their hashes verified and were approved; a pip bump with one changed character in a hash ([#102](https://github.com/DustyStudy/factory-test-target/pull/102)) was not verified and was refused. Dependabot PRs kept their prompt and were approved after "Update branch" ([#88](https://github.com/DustyStudy/factory-test-target/pull/88)) and after `@dependabot rebase` ([#90](https://github.com/DustyStudy/factory-test-target/pull/90)). Merging #90 while its gate run was queued left only the green check. |
| v1.5.0: package hashes, live at `d538693` (2026-12-25) | The hash step reached `pypi.org` through the egress block. New pins with PyPI's hashes ([#86](https://github.com/DustyStudy/factory-test-target/pull/86)) and a patch bump made by hand ([#93](https://github.com/DustyStudy/factory-test-target/pull/93)) were verified and approved. The files of #86 with one changed character in a hash ([#87](https://github.com/DustyStudy/factory-test-target/pull/87)) were not verified, and Claude refused them. |
| v1.5.0: Dependabot bumps of pip packages, live at `d538693` (2026-12-25) | Three minor bumps ([#88](https://github.com/DustyStudy/factory-test-target/pull/88), [#89](https://github.com/DustyStudy/factory-test-target/pull/89), [#90](https://github.com/DustyStudy/factory-test-target/pull/90)) were approved. Two major ones ([#91](https://github.com/DustyStudy/factory-test-target/pull/91), [#92](https://github.com/DustyStudy/factory-test-target/pull/92)) were refused because the release notes need a person. |
| v1.5.0: "Update branch" on a Dependabot PR, live at `2933442` (2026-12-25) | [#89](https://github.com/DustyStudy/factory-test-target/pull/89): the head was a merge commit by the owner, `is-dependabot` still said true, and Claude passed the new head. GitHub had moved the App's approval to that commit by itself. It did not move the approval on #93 when a merge commit added a file. |
| v1.5.0: merging while the gate starts, live (2026-12-25) | At `d538693` [#86](https://github.com/DustyStudy/factory-test-target/pull/86) still got a false red check, because GitHub attached no PR to the run. Fixed; at `2933442` the same steps on [#89](https://github.com/DustyStudy/factory-test-target/pull/89) posted nothing and left the success in place. |
| v1.5.0, offline | The merge check accepted 34 of 34 real "Update branch" merges made by GitHub in three repos, and the hash check passed a real hand-made bump ([grc-evidence-automation PR #96](https://github.com/DustyStudy/grc-evidence-automation/pull/96)) against PyPI. |
| v1.4.1 release candidate, live at `45df20a` with `ai_approves: high` (2026-12-24) | A README fix on a branch updated from `main` rated low, got the App's approval and passed ([PR #96](https://github.com/DustyStudy/factory-test-target/pull/96), `abbd0f3`). Its first commit also added an image: the rules rated it low, and Claude refused the unexplained binary. A PR that changes a workflow and undoes it again ([PR #97](https://github.com/DustyStudy/factory-test-target/pull/97)) and one with a Git LFS pointer ([PR #98](https://github.com/DustyStudy/factory-test-target/pull/98)) rated high and failed at 0 of 2 approvals, although Claude said PASS. Not run live: two merge bases, a push by another bot, a fork PR on the same commit, a Dependabot PR. Those are covered by unit tests only. |
| v1.4.1: old and new rules compared, offline | 947 merged PRs from 10 repos: none is rated lower than by v1.4.0. About 30 are rated higher, mostly for scanner ignore files, dependency files and possible secrets. |
| v1.4.0: `ai_approves: high`, live at `350e5f4` (2026-12-24) | Clean PRs that change a README ([#77](https://github.com/DustyStudy/factory-test-target/pull/77)), a helper ([#78](https://github.com/DustyStudy/factory-test-target/pull/78)) and a workflow ([#79](https://github.com/DustyStudy/factory-test-target/pull/79), high) each got one approving review from the App and a passing check with no human approval. A PR with a planted divide-by-zero ([#80](https://github.com/DustyStudy/factory-test-target/pull/80)) was refused, and the reason named the bug. The App's review re-ran the gate once. With a ruleset asking for one approval, #79 stayed `REVIEW_REQUIRED`. |
| v1.4.0: a Dependabot PR, live at `714c69b` (2026-12-24) | [PR #82](https://github.com/DustyStudy/factory-test-target/pull/82): the run read both environment secrets, `is-dependabot` said true and the AI step ran with the Dependabot prompt. It answered `CHANGES`, because the bump moved this gate's own pin between two unreleased commits. The first live approval of a routine Dependabot bump came the same day, at v1.4.0: [grc-evidence-automation PR #91](https://github.com/DustyStudy/grc-evidence-automation/pull/91), a patch bump of an action. |
| v1.4.0: Dependabot prompt, offline | 10 real and 3 tampered Dependabot diffs, one run each, through the CLI on a subscription login, not the gate's `--bare` call: 6 routine bumps passed; 4 real PRs with lockfile, engine or constraint problems and all 3 tampered ones were refused. |
| Unit tests (165) on the gate repo | v1.6.0 candidate (`07a9184`): 163 passed on Windows 11 and 2 were skipped there. CI (lint, tests, gitleaks, zizmor, Trivy, CodeQL) was green on PR 50. |
| Unit tests (161) and CI on the gate repo (lint, gitleaks, zizmor, Trivy, CodeQL) | v1.5.0 candidate (`a21bb6c`): of 161 tests, 159 passed on Windows 11 and 2 were skipped there: one needs symlinks, the other POSIX filenames with invalid UTF-8 bytes. CI, including the unit tests on Ubuntu, passed on PR 46 |
| v1.3.0 release candidate, live at `6bd379c` on the pinned CLI 2.1.317 (2026-12-02) | All three tiers ran as designed. One docs file rated low and passed at 0 of 0 ([PR #65](https://github.com/DustyStudy/factory-test-target/pull/65), $0.0050). Eleven docs files rated medium from the rules and failed at 0 of 1 ([PR #66](https://github.com/DustyStudy/factory-test-target/pull/66), $0.0085). A test file renamed and cut by one test rated high ("test file shrunk") with AI CHANGES and failed at 0 of 2 ([PR #67](https://github.com/DustyStudy/factory-test-target/pull/67), $0.0062). All took 3 turns. The invalid-UTF-8 path fix and the CLI timeout are unit-tested only |
| v1.1.0 changes, live at `f5387ac` (2026-11-29) | Partly run. Low tier posted success ([PR #46](https://github.com/DustyStudy/factory-test-target/pull/46), [PR #47](https://github.com/DustyStudy/factory-test-target/pull/47)) and high tier failed at 0 of 2 approvals ([PR #48](https://github.com/DustyStudy/factory-test-target/pull/48)), so the new base lookup works on those. Medium tier failed as designed at 0 of 1 approvals ([PR #49](https://github.com/DustyStudy/factory-test-target/pull/49), 11 changed docs files at `bd492b3`, rules medium, AI low and PASS); the same PR at 10 files (`49305f3`) rated low and passed, so the size threshold behaves as SPEC states (over 10). The submodule, symlink and rename changes ran as designed ([PR #50](https://github.com/DustyStudy/factory-test-target/pull/50), [PR #51](https://github.com/DustyStudy/factory-test-target/pull/51), [PR #52](https://github.com/DustyStudy/factory-test-target/pull/52)): a new submodule with `ignore = all` was reported as a pointer change and rated high, a test replaced by a symlink counted as a deleted test and rated high, and one rename plus nine new files counted as ten files and rated low. A submodule pointer with no `.gitmodules` entry failed the gate at checkout with an error and no rating (fails closed). A bump of a submodule already on the default branch, and re-rating after a policy change, have not run live |
| Require review from Code Owners, `f5387ac`, test ruleset with 0 required approvals and the check pinned to the App | **Did not block a code-owned change by its own author.** [PR #47](https://github.com/DustyStudy/factory-test-target/pull/47) changed `docs/security/`, whose only code owner is the PR author, the sole collaborator. The gate passed it as low with 0 of 0 approvals, GitHub reported it mergeable, and it merged as `73df73c` with no review. Two possible causes were not separated: the author being the only owner, or the zero approval count |
| Wrong App ID (token mint fails), `f5387ac` | Behaves as documented. [Run 46266501642](https://github.com/DustyStudy/factory-test-target/actions/runs/46266501642) failed at the mint step and posted nothing. The earlier success on `9ade3f9` ([PR #46](https://github.com/DustyStudy/factory-test-target/pull/46)) stayed the newest App check, and GitHub still reported the PR as CLEAN. A commit pushed during the failure (`77eb4d5`) got no check and was blocked with every other check passing. After the ID was restored, the gate posted success on `77eb4d5`. This tested a wrong ID, not a GitHub App outage or a rotated key |
| v1.2.0 changes (schema-checked AI rating), live at `a82dac3` on the pinned CLI 2.1.317 (2026-11-29) | All three tiers ran as designed. A docs change rated low and passed with 0 of 0 approvals ([PR #55](https://github.com/DustyStudy/factory-test-target/pull/55)). A 125-line change to three shared helpers, with the rules at low, was rated medium and PASS by the AI and failed at 0 of 1 approvals ([PR #57](https://github.com/DustyStudy/factory-test-target/pull/57)). A small behavior change with a test rated **low** and passed with no human ([PR #56](https://github.com/DustyStudy/factory-test-target/pull/56)): the prompt allows low for a small change the AI can fully verify. The run logs show `success` and 3 turns for all three ($0.0055, $0.0110 and $0.0063 in that order). High from the rules: a harmless helper in an `auth/` folder, AI medium and PASS, failed at 0 of 2 approvals ([PR #58](https://github.com/DustyStudy/factory-test-target/pull/58), 2 turns, $0.0051). High from the AI: a shell injection on a path the rules rate low, AI high and CHANGES, failed ([PR #59](https://github.com/DustyStudy/factory-test-target/pull/59), 3 turns, $0.0074). Semgrep also failed that PR. **Reused rating:** a bot's comment review on PR #59 started a second run ([run 46277256652](https://github.com/DustyStudy/factory-test-target/actions/runs/46277256652)) on the same commit. It used the cached rating, skipped the rules, the CLI install and the AI call, and posted the same failing verdict. It also cancelled the first run, after that run had posted its verdict; that verdict stood. Not run live on this code: a failed or rejected rating, a missing prompt, a schema retry, a diff over the size cap, and an open PR carried over from v1.1.0 getting its fresh rating. At the v1.2.0 tag (`9249c29`): a 57,090-byte change of three docs files rated low and PASS, passed with 0 of 0 approvals ([PR #62](https://github.com/DustyStudy/factory-test-target/pull/62), 3 turns, $0.072). That is one run on plain-English tables; the AI said it spot-checked rows |
| Schema-checked AI rating, offline | Unit tests run the real `ai_rate.sh` against a stand-in CLI. A probe of the same CLI call with `--json-schema` returned a validated `structured_output` in 32 of 32 calls (Sonnet 5.5, four synthetic cases, CLI 2.1.330, 2026-11-29). The eval was rerun on it and met its pass bar ([docs/AI_RATING_EVAL.md](docs/AI_RATING_EVAL.md)). |
| Earlier runs | The rows below ran on the v1.0.0 release candidate or earlier |
| Trigger, caller, gate and App check, end to end | Pass: [PR #36](https://github.com/DustyStudy/factory-test-target/pull/36) (low tier) posted `pr-risk-gate` success as the App |
| Environment secrets reach the reusable gate (App key and Anthropic key), with no repository-level copies | Pass: PR #36 mint and AI rating both succeeded |
| High tier with AI review CHANGES | Fail as designed: [PR #37](https://github.com/DustyStudy/factory-test-target/pull/37) (dependency pin), 0 of 2 approvals |
| Release candidate, low tier (docs only) | Pass: [PR #40](https://github.com/DustyStudy/factory-test-target/pull/40) posted success, 0 of 0 approvals, at `f0a7f15` and again at `20f232f` |
| Release candidate, medium tier with AI PASS and 0 approvals | Fail as designed: [PR #41](https://github.com/DustyStudy/factory-test-target/pull/41), 0 of 1 approvals. The first run found the failure step posting a generic error over the verdict (a listing race). Fixed with `--verdict-posted`; the re-run at the fix kept the verdict newest |
| Medium tier with AI PASS and 0 approvals (solo mode, since replaced) | Pass: [PR #38](https://github.com/DustyStudy/factory-test-target/pull/38). Current policy needs 1 human approval for medium, so this result no longer applies |

**Not tested live.** [docs/SECOND_MAINTAINER_TEST_PLAN.md](docs/SECOND_MAINTAINER_TEST_PLAN.md) has the steps for the items marked T1 to T5:
- A PR approved by a second person: medium passing with 1 approval, and high passing with 2. Needs a second collaborator (T4; high needs a third account).
- A PR into a non-default base (should fail), and a fork PR (should fail).
- A cancelled or failed run leaving a failing check rather than an earlier success.
- The shared-commit refusal (two open PRs with the same head commit).
- A GitHub App outage or a rotated App key (only a wrong App ID was run).
- Whether Require review from Code Owners blocks a PR whose author is not a code owner, and whether that owner's approval unblocks it, with a native count of 0 and of 1. Needs a second collaborator (T1).
- A revoked approval, and a new approval after it. Needs a second GitHub account (T2, T3).
- Whether the code-owner rule still blocks a security-owned PR while the gate's success is stale after a failed mint (T5).
- A PR that drops its review trigger, and a retarget that re-runs the gate.
- Rotating the App key.
- A low-risk PR on unowned paths merging under the exact ruleset from Setup step 6. [PR #46](https://github.com/DustyStudy/factory-test-target/pull/46) was CLEAN under the test ruleset above but was not merged, and the test ruleset was not a full copy of step 6.
- The pusher lookup with the App's token (`repos/R/activity`, Metadata read), and an approval by the person who pushed the head commit not counting (T3).

## Setup

1. **Create the GitHub App** in the organisation or account that owns the target repos. Permissions: Checks read and write, Pull requests read (read and write if you set `ai_approves`), Contents read, Metadata read. No webhook. Install it on the target repos only.
2. **Create the environment** `pr-risk-gate` in each target repo. Under deployment branches, allow only the default branch.
3. **Store the secrets in the environment**, not as repository secrets: `PR_RISK_APP_KEY` (the App's private key) and `ANTHROPIC_API_KEY`. The App ID goes into the caller (step 4), not into a repository variable: any writer can edit one. Remove any repository secrets with these names. Keep no write deploy key and no personal token as a repository secret either: any writer can push with it under another person's name. Put those in an environment limited to the default branch.
   The gate job sets `environment: pr-risk-gate` and reads both secrets by these names. The caller job passes both by name (`PR_RISK_APP_KEY: ${{ secrets.PR_RISK_APP_KEY }}`, `ANTHROPIC_API_KEY: ${{ secrets.ANTHROPIC_API_KEY }}`), and the gate job's environment supplies the values. No repository-level secret may exist with either name. Verified on the test repo: PR #36 rated low with an AI PASS and posted its check through the App.
4. **Copy the workflows** to the target repo's default branch:
   - `examples/pr-trigger.yml` as `.github/workflows/pr-trigger.yml`.
   - `examples/caller.yml` as `.github/workflows/pr-risk-gate.yml`. Replace the placeholder SHA with the full commit SHA of the gate release you have reviewed, and `app_id` with your App's ID.
5. **Add CODEOWNERS.** Copy `CODEOWNERS.example` to `.github/CODEOWNERS` and fill in the owners. List only security-owned paths, and give each a team of at least two people with write access, so that every author has a code owner other than themselves. A solo maintainer cannot meet this: with one person there is no GitHub-enforced human approval on security-owned changes, and the gate is not a substitute for it. Say so wherever you describe the repo's controls. A catch-all `*` owner makes every PR need a code owner's approval, so low-risk PRs could no longer merge without a human.
6. **Add a branch ruleset** on the default branch:
   - Require status check `pr-risk-gate`, with its source pinned to the App.
   - Require branches to be up to date before merging. GitHub starts no gate run when the default branch moves, so without this an earlier success stands even if the same PR would now undo a newer change.
   - Require your existing CI checks too. The gate does not replace tests.
   - Require approving reviews: **0**. The gate adds its count per tier (0, 1 or 2) on top. Whether GitHub enforces the next rule at a count of 0 is not verified (Known limits). If test T1 shows it does not, set this to **1**; a low-risk PR then needs one human too.
   - Require review from Code Owners. This is the GitHub-enforced human approval on security-owned paths, and the gate does not replace it.
   - CODEOWNERS must own `.github/workflows/` (`CODEOWNERS.example` does), so the code-owner rule above covers a PR that edits its workflows.
   - Dismiss stale approvals on new pushes. Required, not optional. A PR can rename or delete its own copy of `pr-trigger.yml`, and `pull_request_review` runs the PR's copy, so review events then stop re-running the gate. A dismissed or withdrawn approval may then not re-run the gate, and the earlier success stands until the next push. GitHub's own dismissal and its code-owner rule on `.github/workflows/` are what still hold in that case.
   - Leave "Require approval of the most recent reviewable push" **off**. GitHub documents it as requiring someone other than the last pusher to approve, so it would give low-risk PRs a human requirement, and a ruleset cannot scope it by risk tier (rulesets target branches, and bypass lists name actors, not PRs). The gate enforces the same rule on the tiers that need humans: an approval counts only on the head commit and never from the person who pushed it.
   - Block bypass for everyone, including admins.

## Tests

```
python -m unittest discover -s tests -v
```

`bash scripts/check.sh` runs the unit tests and the lint checks the way CI does (`lint` or `test` runs one part). It needs python3, git, jq, shellcheck and ruff on PATH; install ruff with `pip install --require-hashes --only-binary=:all: -r requirements-dev.txt` (the hash is for the Linux wheel).

How good the AI rating is, is a separate question: [docs/AI_RATING_EVAL.md](docs/AI_RATING_EVAL.md) describes a hand-run eval on synthetic pull requests and its results.

## License

MIT, see `LICENSE`.
