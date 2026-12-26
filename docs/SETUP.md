# Setup

Before you start:

- **Public repos need an Actions event policy that allows `pull_request_target`.** Without it the gate never runs, and a ruleset that requires the check blocks every PR. The steps are in [Known limits](SECURITY_MODEL.md#known-limits).
- **Private repos need a paid GitHub plan** for an environment with branch rules.
- Read [Known limits](SECURITY_MODEL.md#known-limits) before you rely on the gate, above all if you are the only maintainer.

## Steps

1. **Create the GitHub App** in the organisation or account that owns the target repos. Permissions: Checks read and write, Pull requests read (read and write if you set `ai_approves`), Contents read, Metadata read. No webhook. Install it on the target repos only.
2. **Create the environment** `pr-risk-gate` in each target repo. Under deployment branches, allow only the default branch.
3. **Store the secrets in the environment**, not as repository secrets: `PR_RISK_APP_KEY` (the App's private key) and `ANTHROPIC_API_KEY`. The App ID goes into the caller (step 4), not into a repository variable: any writer can edit one. Remove any repository secrets with these names. Keep no write deploy key and no personal token as a repository secret either: any writer can push with it under another person's name. Put those in an environment limited to the default branch.
   The gate job sets `environment: pr-risk-gate` and reads both secrets by these names. The caller job passes both by name (`PR_RISK_APP_KEY: ${{ secrets.PR_RISK_APP_KEY }}`, `ANTHROPIC_API_KEY: ${{ secrets.ANTHROPIC_API_KEY }}`), and the gate job's environment supplies the values. No repository-level secret may exist with either name. Verified on the test repo: PR #36 rated low with an AI PASS and posted its check through the App.
4. **Copy the workflows** to the target repo's default branch:
   - [`examples/pr-trigger.yml`](../examples/pr-trigger.yml) as `.github/workflows/pr-trigger.yml`.
   - [`examples/caller.yml`](../examples/caller.yml) as `.github/workflows/pr-risk-gate.yml`. Replace the placeholder SHA with the full commit SHA of the gate release you have reviewed, and `app_id` with your App's ID.
5. **Add CODEOWNERS.** Copy [`CODEOWNERS.example`](../CODEOWNERS.example) to `.github/CODEOWNERS` and fill in the owners. List only security-owned paths, and give each a team of at least two people with write access, so that every author has a code owner other than themselves. A solo maintainer cannot meet this: with one person there is no GitHub-enforced human approval on security-owned changes, and the gate is not a substitute for it. Say so wherever you describe the repo's controls. A catch-all `*` owner makes every PR need a code owner's approval, so low-risk PRs could no longer merge without a human.
6. **Add a branch ruleset** on the default branch:
   - Require status check `pr-risk-gate`, with its source pinned to the App.
   - Require branches to be up to date before merging. GitHub starts no gate run when the default branch moves, so without this an earlier success stands even if the same PR would now undo a newer change.
   - Require your existing CI checks too. The gate does not replace tests.
   - Require approving reviews: **0**. The gate adds its count per tier (0, 1 or 2) on top. Whether GitHub enforces the next rule at a count of 0 is not verified ([Known limits](SECURITY_MODEL.md#known-limits)). If [test T1](SECOND_MAINTAINER_TEST_PLAN.md) shows it does not, set this to **1**; a low-risk PR then needs one human too.
   - Require review from Code Owners. This is the GitHub-enforced human approval on security-owned paths, and the gate does not replace it.
   - CODEOWNERS must own `.github/workflows/` (`CODEOWNERS.example` does), so the code-owner rule above covers a PR that edits its workflows.
   - Dismiss stale approvals on new pushes. Required, not optional. A PR can rename or delete its own copy of `pr-trigger.yml`, and `pull_request_review` runs the PR's copy, so review events then stop re-running the gate. A dismissed or withdrawn approval may then not re-run the gate, and the earlier success stands until the next push. GitHub's own dismissal and its code-owner rule on `.github/workflows/` are what still hold in that case.
   - Leave "Require approval of the most recent reviewable push" **off**. GitHub documents it as requiring someone other than the last pusher to approve, so it would give low-risk PRs a human requirement, and a ruleset cannot scope it by risk tier (rulesets target branches, and bypass lists name actors, not PRs). The gate enforces the same rule on the tiers that need humans: an approval counts only on the head commit and never from the person who pushed it.
   - Block bypass for everyone, including admins.

To let Claude approve up to a tier, read [Claude as the approver](AI_APPROVALS.md) first.
