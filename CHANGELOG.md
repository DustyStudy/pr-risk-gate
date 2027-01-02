# Changelog

What changed in each release, and what to do when you upgrade. Pin the caller to a release's full commit SHA.

## v1.7.0 (2027-01-02)

Security fixes from a review of v1.6.0. Each gap below was shown with a script before it was closed.

- **A rating can no longer be re-rolled on the same commit.** A second PR on the commit, opened and closed again, made the gate post a failure without a rating, and the next run asked Claude afresh. The gate now uses the newest stored rating that matches the PR.
- **A re-run cannot bring back an older gate.** Once the caller on the default branch has changed, the gate refuses to re-run a run that started with the old one, which would use the old pin and the old `ai_approves`.
- **Every gate upgrade re-rates open PRs.** The rating's fingerprint now also covers `gate.py`, the gate workflow and the pinned Claude Code version.
- **Claude no longer approves a hidden Unicode character.** With `ai_approves: high` its PASS was enough. More invisible characters are found: variation selectors that carry data, Hangul fillers, invisible characters that carry data or sit inside a name, and any of them in a file name.
- **More files that run code, define infrastructure, hold secrets or pin dependencies are rated.** Among them twins of names that were already covered (`.pytest.ini`, `lefthook.toml`, `.pnpmfile.mjs`), `crypto.py` and `*encrypt*`, `.env` files by environment, key and state files, CloudFormation, CDK, Pulumi, Bicep and Kubernetes files, and the build files of more languages. `docs/secrets.md` and `docs/credentials.md` now rate high, like `docs/auth.md`.
- **Compiled code rates high** (`.jar`, `.so`, `.dll`, `.wasm`, `.pyc` and others): the diff does not show what it does.
- **A protected file reached through a symlink is rated.** With `.claude -> agent`, an edit to `agent/settings.json` rated low. So did a new link `scripts -> tools`. A link that leaves the repository rates high.
- **A text or binary file renamed to code, or linked under a code name, rates medium** and needs a person, because the diff hides the content.
- **More token formats**: GitLab, npm, PyPI, Stripe, Google, OpenAI, Hugging Face, Slack webhooks and GitHub's newer app tokens, also in UTF-16 files. A token that Claude quotes is now redacted to its end, not only its prefix.
- **The hash check covers npm commands and quoted pip options.** A lock entry could point a command such as `eslint` at another package's file, and a pip hash option written with quotes was not seen.
- **Carriage returns cannot hide code.** One inside a line of code rates high, because Python and JavaScript end a comment there while GitHub shows one line. The line ends that only pip knows count in requirements files. Claude sees a carriage return as `[CR]`, which the PR's own text cannot imitate, and bytes that are not UTF-8 no longer switch the count off.
- **A rating with a very long file name is stored**, so a `CHANGES` on it cannot be re-rolled either.
- **A PR inside someone's fork cannot block yours.** GitHub also lists a fork's own PR when its head is your branch, and the gate could look up its number here.
- **Path rules are about four times faster** on a large PR, with more than twice as many rules.

Upgrade: set the caller's pinned SHA to the release commit. The policy changed, so expect one fresh AI rating per open PR, now after every upgrade. To repeat a gate run from before the upgrade, re-run the PR's `pr-trigger` run. No setup, permission or secret changes.

## v1.6.0 (2026-12-25)

- **A person can clear a new major version.** Until now Claude answered `CHANGES` on every major version bump, and that fails the check whoever approves, so such a PR could only merge with the gate switched off. It now answers `MAJOR`, and the check passes once the people it needs have approved. See [Major versions](docs/AI_APPROVALS.md#major-versions). This loosens the gate: with `ai_approves: high`, one person's approval now passes a major bump that nothing passed before.

Upgrade: set the caller's pinned SHA to the release commit. The prompts changed, so expect one fresh AI rating per open PR. No setup, permission or secret changes.

## v1.5.0 (2026-12-25)

- **"Update branch" keeps Dependabot's prompt.** The gate accepts a merge of the default branch on a Dependabot PR when git, repeating the merge, gets exactly the same files. See [Dependabot PRs](docs/AI_APPROVALS.md#dependabot-prs).
- **Package hashes are checked against PyPI and npm.** When every hash a PR adds is published for its release, Claude is told so and no longer refuses the PR because a diff cannot show it. See [Bumps made by hand](docs/AI_APPROVALS.md#bumps-made-by-hand).
- **No false failure on a merged PR.** Merging while the run started by Claude's own approval was still going left a red `pr-risk-gate` check on the merged commit. The gate now posts nothing once that commit is merged into the default branch, including when GitHub no longer attaches the merged PR to the run. A commit that also heads an open PR still gets its check, and a run that is cancelled around the merge can still leave a red one.

Upgrade: set the caller's pinned SHA to the release commit. The prompts changed, so expect one fresh AI rating per open PR. No setup, permission or secret changes. The gate job may now also reach `pypi.org`.

## v1.4.1 (2026-12-25)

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

## v1.4.0 (2026-12-24)

An opt-in approver, and fixes from a security review (2026-12-13).

- **Claude can be the approver, if you opt in.** The new workflow input `ai_approves` (default `none`, no change) lets a PASS replace the human approvals up to a tier, and the App then posts an approving review. See [Claude as the approver](docs/AI_APPROVALS.md).
- **Dependabot PRs get their own prompt** (`prompts/dependabot.md`), with or without `ai_approves`, once the gate has checked that every commit is Dependabot's.
- **A Claude call that fails is no longer cached, and its API error is in the job log.** Before, a bad key or an outage stuck to the commit until the next push, and the log showed only `CLI exit 1`.
- **Code that CI or dev tooling runs rates high.** It sat outside `.github/` and rated low, so a small change could merge with no human. A new high rule covers `Makefile` and `*.mk`, `action.yml`/`action.yaml` in any directory (a local action), `.pre-commit-config.yaml`, `conftest.py`, `setup.py`, `setup.cfg`, `tox.ini`, `noxfile.py`, `build.rs`, the Gradle wrapper (`gradlew`, `gradle-wrapper.properties`), `.devcontainer/` and `.devcontainer.json`, `.vscode/tasks.json`, `.claude/`, `.npmrc`, `.yarnrc`, `.yarnrc.yml`, `bunfig.toml`, `pip.conf` and the lockfiles `uv.lock`, `bun.lock`, `bun.lockb` and `composer.lock`. A second high rule, `Script that a workflow runs`, is the list to extend with your own workflow scripts ([Design](docs/SECURITY_MODEL.md#design)).
- **The cached rating is bound to the merge base.** The marker now holds `base`, the merge base the rated diff started from, and the cache is used only when it still matches. `gate.py rating-cache get` and `gate.py run` take a required `--merge-base`, which the gate workflow computes.
- **Setup requires "Dismiss stale approvals" and code-owner review on `.github/workflows/`**, and says why: a PR that drops its review trigger stops review events from re-running the gate.
- **Claude agent baseline (repo tooling only; the gate, its policy and callers are unchanged).** `scripts/check.sh` runs the fast checks: `lint` (shellcheck, ruff, py_compile, no event interpolation in run blocks) and `test` (unit tests). CI's required `Lint (shellcheck, ruff, compile)` and `Unit tests` jobs call it, so their names stay the same. Ruff installs from the hash-pinned `requirements-dev.txt`. Gitleaks, zizmor and Trivy stay in CI only. A Stop hook in `.claude/settings.json` runs `check.sh` before Claude ends a turn in a cloud session and gives up after 3 failed tries. `REVIEW.md` sets what Claude's code review treats as Important here, and CODEOWNERS now also lists `scripts/ai_rate.sh`, `scripts/check.sh`, `tests/`, `.claude/`, `requirements-dev.txt` and `REVIEW.md`. Deny rules block Claude's Edit tool from changing the hook, the settings and `check.sh`; they are a guardrail only, because a shell command can still write those files, so CI is the gate.
- **Claude Code is installed from a hash-pinned lockfile.** The gate runs `npm ci --ignore-scripts` from `.github/claude-code/package-lock.json` (still 2.1.317), then the package's own installer. Dependabot proposes bumps. No setup or secret changes for callers.

Upgrade: set the caller's pinned SHA to the release commit. The policy changed and old markers have no `base`, so expect one fresh AI rating per open PR on its next gate run. No setup, permission or secret changes beyond the ruleset settings above.

## v1.3.2 (2026-12-04)

Security fix for residual risk R3.

- **The AI reason is redacted in the check run.** `gate.py` replaces matches of the policy's `secret_patterns` and any opaque token of 32 or more characters with `[redacted]`, in the summary and in the cached-rating marker, so a secret the model quotes from the diff is not shown. A short or unusual secret can still show, and a full commit SHA in a reason is also hidden.

`risk.py`, `ai_rate.sh`, the policy, the prompt, the permissions, both example workflows and the Claude Code pin (2.1.317) are unchanged, so ratings and the eval evidence are as in v1.3.1. Ratings cached by v1.3.1 are reused and shown redacted. 117 unit tests pass.

## v1.3.1 (2026-12-04)

Security hardening of the gate job (residual risk R5). The gate code in v1.3.1 is the same as at `207949c`, where the live test below ran; the release commit adds documentation only.

- **Egress from the gate job is blocked.** harden-runner moves from `egress-policy: audit` to `block` and allows only `api.anthropic.com`, `api.github.com`, `github.com` and `registry.npmjs.org` (port 443), so a compromised npm package can no longer send the Anthropic key or the App token anywhere else. The AI step sets `CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1`, which stops Claude Code's telemetry call. A test pins the list.
- **Known limits name the `pull_request_target` event policy** that public repositories need since 2026-12-02.

`risk.py`, `ai_rate.sh`, the policy, the prompt, the permissions, both example workflows and the Claude Code pin (2.1.317) are unchanged. Live on the fixture with the gate at `207949c` (2026-12-04): a docs PR rated low and passed, harden-runner logged calls only to the four allowed endpoints and blocked none ([run](https://github.com/DustyStudy/factory-test-target/actions/runs/47357990047)). 116 unit tests pass.

## v1.3.0 (2026-12-02)

The gate code in v1.3.0 (`0523965`) is the same as at `6bd379c`, where the [live tests](docs/TEST_STATUS.md) ran.

Bug fixes from a security review of the v1.2.0 gate code (2026-12-01), plus the documentation merged since v1.2.0. The workflows, their permissions, both example workflows and the Claude Code pin are unchanged.

- **Paths that differ only by invalid UTF-8 bytes now count separately.** `risk.py` decoded git output with replacement characters, so eleven such files counted as one and a medium-size change could rate low. It now decodes with `surrogateescape`.
- **A renamed and shrunk test rates high on every runner.** `risk.py` asked git for renames in its file list but not in its patch, so with `diff.renames=false` a test renamed within `tests/` and cut down missed its high floor. Both calls now pass `-M`.
- **A hung Claude CLI fails closed.** `ai_rate.sh` waited for the CLI without a limit, so a hang ran into the job's 15-minute timeout. The call now runs under `timeout` (`RISK_TIMEOUT`, default 300 seconds, then SIGKILL after 10 more), and a timeout rates the PR high and `CHANGES`.
- **GitHub-enforced code-owner approval is required on security-owned changes.** The AI verdict and the rules only add review; they are not the approval. Setup steps 5 and 6 ask for at least two owners per security-owned path and say when to raise the native count to 1.
- **Known limits name the gaps plainly**: a security-owned change that merged with zero reviews (PR #47), the stale success after a failed mint, and an outsider's fork PR that can fail a check on a shared commit.
- **A test plan for a second maintainer**: [docs/SECOND_MAINTAINER_TEST_PLAN.md](docs/SECOND_MAINTAINER_TEST_PLAN.md).

Upgrade: set the caller's pinned SHA to the release commit. `risk.py` and `ai_rate.sh` changed, so cached ratings are not reused: expect one fresh AI rating per open PR on its next gate run (a push, a review, or an edit of its title). No setup, permission or secret changes.

## v1.2.0 (2026-11-29)

The gate code in v1.2.0 is the code at `a82dac3`, where the [live tests](docs/TEST_STATUS.md) ran. Commits after it change documentation only.

- **The AI rating is schema-checked.** `ai_rate.sh` passes a strict JSON schema to the CLI (`--json-schema`) and reads the rating only from the CLI's validated `structured_output`. Before, it searched the model's free-text reply for JSON; Sonnet 5.5 sometimes ended that reply with a stray `,"`, which rated a harmless pull request high and `CHANGES` (3 of 147 calls in the eval). A reply that fails the schema still rates high.
- **A missing or empty prompt fails closed.** If `prompts/risk.md` cannot be read, or is empty, the PR rates high and the model is not called. Before, the call still ran, with an empty prompt.
- **Open PRs are re-rated on their next gate run.** The rating code changed, so cached ratings from v1.1.0 are not reused. Moving the caller's pin starts no run by itself: an open PR keeps its v1.1.0 result until its next push, review, reopening or edit. Expect one fresh AI rating per open PR.
- **A rating costs more.** The schema adds a second request per call. In a 32-call probe a call cost $0.0053 on average ($0.0035 with a warm prompt cache, $0.0071 with a cold one), against about $0.0021 in the eval before. The eval on the new script cost $0.005 per pull request, and the five live ratings cost $0.0051 to $0.0110 each. The $0.25 budget per call is unchanged. One 57,090-byte diff cost $0.072 live.
- **A hand-run eval of the AI rating was added.** `scripts/eval_ai_rating.py` runs the real `ai_rate.sh` on 49 synthetic pull requests. The gate workflow does not run it, and CI runs only its unit tests. On the schema-checked script Sonnet 5.5 met the eval's pass bar in three runs, with CLI 2.1.330, not the pinned 2.1.317. Results and limits: [docs/AI_RATING_EVAL.md](docs/AI_RATING_EVAL.md).
- **`scripts/json_field.py` is removed.** `ai_rate.sh` checks the reply with `jq` and no longer needs `python3`. `risk.py` and `gate.py` still do.

Upgrade: set the caller's pinned SHA to that release commit. Then trigger a run on each open PR (a push, a review, or an edit of its title), or its earlier result stands. No setup, permission or secret changes: the gate workflow's inputs, secrets and permissions, both example workflows and the Claude Code pin (2.1.317) are the same as in v1.1.0.

## v1.1.0 (2026-11-29)

The gate code in v1.1.0 is the code at `f5387ac`, where the [live tests](docs/TEST_STATUS.md) ran. Commits after it change documentation only.

- **Submodule pointer changes rate high.** A gitlink bump pulls in code the diff does not show. It used to rate low, and a `.gitmodules` `ignore = all` hid it from both the rules and the AI.
- **A test replaced by a symlink counts as a removed test** (high).
- **A rename counts as one changed file** for the size thresholds. Both of its paths still match the path rules.
- **The gate rates against the PR's current base**, read from the PR with the App token, not the base in the event. Re-running an old run after a retarget can no longer rate a smaller diff.
- **A gate upgrade re-rates open PRs.** The cached rating is bound to the policy it was made under. Expect one fresh AI rating per open PR after you move the caller's pin.

Upgrade: set the caller's pinned SHA to that release commit. No setup, permission or secret changes.

## v1.0.0 (2026-11-24)

First release.
