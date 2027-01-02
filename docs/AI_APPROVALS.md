# Claude as the approver (opt-in)

By default the gate can only add review requirements, never remove one. The opt-in setting `ai_approves` changes that: Claude's PASS then replaces the human approvals up to a tier you choose. It is off (`none`) unless you set it. The sections on [Dependabot PRs](#dependabot-prs), [bumps made by hand](#bumps-made-by-hand) and [major versions](#major-versions) apply with or without it.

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
- the rules found a possible secret in an added line, a changed submodule or Git LFS pointer, a symlink that leaves the repository, a text or binary file renamed or linked to a code name, or a change that the PR undoes again: Claude cannot see that content. The same goes for a hidden Unicode character: what the text shows is not what runs;
- a person with write access has requested changes and has not since approved. A dismissed review counts the same, because the PR author can dismiss one; so does an approval that GitHub dismissed on a push, until that person approves again;
- Claude's approval of this commit was dismissed, by a person or by GitHub. It approves again only after a new push.

The human count for low risk is 0, so on a low-risk PR the last two only withhold Claude's review: the check still passes. The gate does not withdraw a review Claude already posted; at medium and high risk the check then fails until people approve.

What you accept by turning it on:

- **One model call that sees only the diff becomes the approval.** It does not see the rest of the repository or run anything. A bug it misses, or a prompt injection that makes it say PASS, passes the gate with no human review. With `high` that includes workflows, IAM and infrastructure. Use `high` only where the person who merges reads the change. With more than one maintainer, use `medium` or lower.
- **Your CI checks must be required in the ruleset**, or a PR whose tests fail can still merge.
- **`pr-risk-gate` must be a required check, and stale approvals must be dismissed on push.** Claude's review alone is not enough: it stays on the PR if the same commit later rates worse, and then only the failing check blocks the merge. The same holds for a PR retargeted to another branch, so set both rules on every branch that requires approvals.

Setup: give the App **Pull requests: read and write**, accept the new permission on its installation, then set `ai_approves` in the caller. Without the permission the mint step fails and no check is posted.

**GitHub does not count the App's review toward a ruleset's required approvals.** On a live test (2026-12-24, the App with Contents read) a PR with the App's approval and every check green stayed at `REVIEW_REQUIRED`. So leave the native count at 0 and let the required `pr-risk-gate` check hold the merge. The review event the App fires runs the gate once more, and it stops there. An App's review is not a code-owner approval, so "Require review from Code Owners" still needs a person.

## Dependabot PRs

A diff cannot show that a new hash or commit SHA is genuine, so on the ordinary prompt Claude refuses most routine Dependabot bumps. When Dependabot opened the PR, and wrote, signed and pushed every commit in it, the gate adds `prompts/dependabot.md`: Claude then accepts that those values come from Dependabot and looks for what a bump can break. It answers `MAJOR` on a new major version ([below](#major-versions)), and `CHANGES` on a broken or loosened constraint, a lost platform pin, a changed source, or any edit that is not a dependency change. It still rates a dependency change `high`, so only `ai_approves: high` lets Claude approve these PRs. One commit by anyone else puts the PR back on the ordinary prompt. A merge of the default branch, as GitHub's "Update branch" button makes, does not: the gate repeats the merge with git and accepts it only if the files come out identical, so an edit or a settled conflict inside the merge counts as someone's commit.

This trusts Dependabot and the registry, not the new version's code, which nobody has read. Set a `cooldown` in `dependabot.yml` so a hijacked release has time to be found (security updates skip it), and require CI.

## Bumps made by hand

For any other PR, the gate looks up the package hashes it adds (`scripts/hashes.py`): the `--hash=sha256:` pins in pip requirements files on PyPI, and the `integrity` values in npm lock files (`lockfileVersion` 3) on npm. Only if every one is published for exactly that package and version, and not yanked, it adds `prompts/hashes.md`, which tells Claude so. One hash, pin or entry that the gate cannot check, or an npm entry with a command that the registry does not list for the package, leaves the ordinary prompt. Not covered: other lock files (uv, Poetry, Yarn, pnpm), private registries, action SHAs and container digests. A changed script or doc that mentions `--hash` or a `sha256:` value cannot be checked either.

This proves that a hash is the registry's, not that the release is safe. The lookup sends the names and versions of newly pinned packages to pypi.org and registry.npmjs.org, which matters if a private repo pins packages with confidential names.

## Major versions

A new major version (for a 0.x package, a new minor one) can break things that only its release notes say. On a bump that the gate vouches for, by either of the two ways above, Claude answers `MAJOR` when that is the only open point. Any other problem in the same PR still makes it `CHANGES`, which no approval clears.

`MAJOR` is never Claude's approval, and it always needs a person, also at low risk:

| `ai_approves` | People who must approve |
|---|---|
| covers the PR's tier | 1 |
| does not cover it, or is `none` | the tier's count, at least 1 (high: 2) |

One more is needed when a bot other than Dependabot pushed the head commit.

Read the release notes, then approve the PR on GitHub. The usual rules for an approval apply: write access, on the head commit, and not from the PR's author or from the person who pushed that commit. "Update branch" makes you the one who pushed it, so your own approval then does not count. To update a Dependabot PR, comment `@dependabot rebase`, wait for the new commit, then approve. Approve last: an approval counts only for the commit it was given on.

On any other PR `MAJOR` does not exist: Claude judges a major version bump there like any other change. On a bump made by hand, Claude is told to use it only for packages whose hashes the gate checked, and to answer `CHANGES` on a new major version of anything else, such as an action or a container image. The gate itself does not enforce that split.
