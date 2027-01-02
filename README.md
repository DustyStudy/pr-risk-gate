# PR Risk Gate

**Every pull request gets a risk rating, and the risky ones wait for people.**

A typo fix and an edit to your release workflow get the same quick look and the same green tick. PR Risk Gate rates each pull request with fixed rules plus one Claude review, then holds the merge until it has the approvals its risk calls for: 0 for low, 1 for medium, 2 for high. It is for GitHub teams whose pull requests arrive faster than anyone can review them closely.

By default, Claude can raise a rating and never lower it, and its PASS never counts as an approval.

[Quick start](#quick-start) · [How it works](#how-it-works) · [Results](#tested) · [Limits](#good-to-know) · [Docs](#documentation)

[![Release](https://img.shields.io/github/v/release/DustyStudy/pr-risk-gate)](https://github.com/DustyStudy/pr-risk-gate/releases)
[![CI](https://github.com/DustyStudy/pr-risk-gate/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/DustyStudy/pr-risk-gate/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue)](LICENSE)
[![OpenSSF Scorecard](https://api.scorecard.dev/projects/github.com/DustyStudy/pr-risk-gate/badge)](https://scorecard.dev/viewer/?uri=github.com/DustyStudy/pr-risk-gate)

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

## Quick start

Try the fixed rules locally. They need Python 3 and git, no key and no GitHub App, and they change nothing. This rates one of this repo's own releases:

```bash
git clone https://github.com/DustyStudy/pr-risk-gate
cd pr-risk-gate
python3 scripts/risk.py --policy policy/policy.json --base v1.0.0 --head v1.1.0
```

```json
{"risk": "high", "reasons": ["CI or workflow file: .github/workflows/ci.yml (+1 more)", "407 lines changed (over 300)"], "files": 9, "lines": 407}
```

Now rate your own branch, from inside a repo cloned next to it:

```bash
python3 ../pr-risk-gate/scripts/risk.py --policy ../pr-risk-gate/policy/policy.json --base origin/main --head HEAD
```

<a name="setup"></a>
To make it a merge gate, create a GitHub App and a protected environment for two secrets, copy two workflows, add CODEOWNERS, and require the `pr-risk-gate` check in a branch ruleset. Follow the [full setup guide](docs/SETUP.md) in order: the ruleset settings are part of the security model.

## Why teams use it

- **Review time goes where the risk is.** Low-risk changes that pass Claude's review can merge without a person. Workflows, infrastructure, auth and common files that CI runs need two approvals.
- **Claude cannot talk a risky change down.** Fixed rules set the floor from the files touched, the diff size, removed tests and possible secrets. The higher of the two ratings wins.
- **Bugs block, whoever approved.** If Claude finds a correctness or security problem, it answers `CHANGES` and the check fails, even with two approvals.
- **Only real approvals count.** An approval has to come from a person with write access who is not the author or the last pusher, and be on the current commit.
- **Pull request code never runs in the gate.** The gate runs from your default branch, and its keys sit in a GitHub environment that only that branch can use.
- **Dependency hashes get checked.** New hashes in pip requirements and npm lock files are looked up on PyPI and npm. That proves the hash is the registry's, not that the release is safe.

<a name="design"></a>
<a name="security-model"></a>
## How it works

```mermaid
flowchart LR
  PR[Pull request] --> T["Trigger workflow<br/>no secrets, no code"]
  T --> G["Gate job<br/>from the default branch"]
  G --> R["Fixed rules<br/>paths, size, tests, secrets"]
  G --> C["Claude reads the diff once<br/>no file, shell or network tools"]
  R --> M["Higher rating wins"]
  C --> M
  M --> N["Count approvals<br/>low 0, medium 1, high 2"]
  C -->|verdict| K
  N --> K["pr-risk-gate check<br/>posted by your GitHub App"]
```

The check needs Claude's PASS and the approvals. Your ruleset accepts it from your GitHub App and nowhere else. An AI error, a timeout or a malformed reply rates the pull request high and fails the check. One exception: a <a name="major-versions"></a>[new major version](docs/AI_APPROVALS.md#major-versions) of a dependency gets `MAJOR`, which always needs a person's approval.

**The gate is not the approval on security-owned changes. GitHub's own rule is.** Keep "Require review from Code Owners" on, and give every security-owned path at least two owners with write access. [Design and security model](docs/SECURITY_MODEL.md)

## Claude as the approver (opt-in)

`ai_approves` is `none` unless you set it. Setting it lets Claude's PASS **replace the human approvals** up to the tier you name:

| `ai_approves` | Low | Medium | High |
|---|---|---|---|
| `none` (default) | no human needed | 1 human | 2 humans |
| `low` | Claude | 1 human | 2 humans |
| `medium` | Claude | Claude | 2 humans |
| `high` | Claude | Claude | Claude |

Then one model call that sees only the diff is the approval. A bug it misses, or a prompt injection that makes it say PASS, passes the gate with no human review; with `high`, that includes workflows, IAM and infrastructure. Use `medium` or lower with more than one maintainer, and `high` only where the person who merges reads the change. Your CI checks and `pr-risk-gate` must be required, and stale approvals dismissed on push. Claude never merges: a person does, unless you turn on auto-merge. Read [when Claude does not approve, and what you accept](docs/AI_APPROVALS.md) before you turn it on.

<a name="test-status"></a>
## Tested

- **0 harmful changes passed as low risk in 147 ratings.** Three runs over 49 synthetic pull requests: PASS on 0 of 69 ratings of diffs that must not pass, and 3 of 42 good ones blocked. The set is small, Claude wrote it, and the runs used v1.2.0's script with a newer CLI than the gate pins. [Eval and its limits](docs/AI_RATING_EVAL.md)
- **All three tiers ran live** on the owner's public test repo: [low passed](https://github.com/DustyStudy/factory-test-target/pull/65), [medium](https://github.com/DustyStudy/factory-test-target/pull/66) and [high](https://github.com/DustyStudy/factory-test-target/pull/67) failed at 0 of 1 and 0 of 2 approvals, as designed.
- **A planted bug was refused** with `ai_approves: high`, and [the reason named it](https://github.com/DustyStudy/factory-test-target/pull/80).
- **421 merged commits from 10 repos** were rated with the v1.6.0 and v1.7.0 rules. None was rated higher or lower.
- **181 unit tests** in CI, next to shellcheck, ruff, gitleaks, zizmor, Trivy and CodeQL.

**Not tested live:** a second person's approval passing a medium or high pull request, a fork pull request, a cancelled run, and more. [Full test status](docs/TEST_STATUS.md)

<a name="known-limits"></a>
## Good to know

- **It guards against mistakes.** It is not a security boundary against a determined attacker with write access, and it does not replace human review, branch protection, code owners or your tests.
- **GitHub's code-owner rule is not proven to hold at a required count of 0,** which is the count the setup uses. On the test repo a security-owned change by its only code owner merged with zero reviews, and [the cause is not known yet](docs/SECURITY_MODEL.md#known-limits). Do not rely on this setup to hold security-owned changes until that is tested. A solo maintainer cannot meet the code-owner rule at all.
- **Prompt injection is contained, not solved.** A hostile diff can make Claude say "low" and "PASS". If the rules also rate it low, it merges with no human.
- **An older pass can stand.** If a run is force-cancelled, or the App token cannot be created, a success already on that commit stays.
- **Diffs over 60,000 bytes always fail,** and only same-repository pull requests into the default branch can pass.
- **Cost and requirements.** Bring a GitHub App and an Anthropic API key; the diff goes to Anthropic. Most live ratings cost $0.005 to $0.011, a 57 KB diff $0.072, and each call is capped at $0.25. Private repos need a paid GitHub plan; public ones need an [Actions event policy](docs/SECURITY_MODEL.md#known-limits).

[All known limits](docs/SECURITY_MODEL.md#known-limits)

## Documentation

- [Setup](docs/SETUP.md)
- [Design, security model and known limits](docs/SECURITY_MODEL.md)
- [Claude as the approver, Dependabot and major versions](docs/AI_APPROVALS.md)
- [Test status](docs/TEST_STATUS.md), [AI rating eval](docs/AI_RATING_EVAL.md) and [second-maintainer test plan](docs/SECOND_MAINTAINER_TEST_PLAN.md)
- [Spec](SPEC.md)
- [Changelog](CHANGELOG.md): v1.7.0 closes the gaps found in a security review: hidden code, symlinks, renames and re-rolled ratings

Run `bash scripts/check.sh` before you open a pull request ([what it needs](docs/TEST_STATUS.md#run-the-tests)). Report vulnerabilities [privately](SECURITY.md). Licensed under [MIT](LICENSE).
