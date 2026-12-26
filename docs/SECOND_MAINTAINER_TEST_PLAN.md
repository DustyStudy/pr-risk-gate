# Test plan for a second maintainer

Live tests that need a second person. Nothing here has been run. Each "Expected" is what the code and GitHub's documentation say should happen. Where GitHub's own behaviour is the thing under test (T1, T1c, T5), it is the result hoped for, not a known one.

Run them on the [integration fixture](https://github.com/DustyStudy/factory-test-target), never on a repo that matters. Results go into [Test status](TEST_STATUS.md) as they come out, including the failures.

| Test | Question | Needs |
|---|---|---|
| T1, T1b, T1c | Does GitHub hold a security-owned change for a code owner, with a native count of 0 and of 1? | 2 people |
| T2 | Does a revoked approval block the PR again, in GitHub and in the gate? | 2 people |
| T3 | Does a new approval unblock it, and does a push after approval require a fresh one? | 2 people |
| T4 | Do medium (1 approval) and high (2 approvals) pass with real approvals, and merge? | 2 people, 3 for high |
| T5 | While the gate's success is stale after a failed App token mint, does GitHub's code-owner rule still block a security-owned PR? | 2 people |

## People

- **Author**: `DustyStudy`, repository admin. Opens every PR and changes the settings.
- **Maintainer 2**: a second GitHub account with the **Write** role on the fixture. The invitation must be accepted before the tests start.
- **Maintainer 3** (T4b only): a third account with the Write role. Without one, T4b stops at 1 of 2 approvals and is recorded as such.

Nobody uses an admin bypass during the tests. The ruleset's bypass list stays empty.

## Before you start

`R` below is `DustyStudy/factory-test-target`.

1. **Gate version.** The fixture's caller (`.github/workflows/pr-risk-gate.yml`) pins the gate commit under test. Record the pinned SHA.
2. **Save the current state**, to restore it afterwards:
   ```
   gh api repos/R/rulesets                              # find the ruleset id
   gh api repos/R/rulesets/ID > ruleset-before.json
   gh api repos/R/contents/.github/CODEOWNERS --jq .content | base64 -d > CODEOWNERS-before   # adjust the path if the file is elsewhere
   gh api repos/R/contents/.github/workflows/pr-risk-gate.yml --jq .content | base64 -d | grep app_id   # not a secret
   ```
3. **Ruleset R0** on the default branch. Set exactly these, and record any other rule the ruleset already has:
   - Enforcement status: Active. Bypass list: empty.
   - Require a pull request before merging, with:
     - Required approvals: **0**
     - Dismiss stale pull request approvals when new commits are pushed: **on**
     - Require review from Code Owners: **on**
     - Require approval of the most recent reviewable push: **off**
   - Require status checks to pass: `pr-risk-gate`, source pinned to the gate's GitHub App, plus the CI checks the fixture already requires.
4. **CODEOWNERS C1** on the default branch, so that the Author is not an owner:
   ```
   /docs/security/    @MAINTAINER-2-LOGIN
   ```
   A CODEOWNERS change rates high and cannot merge with two people. The Author sets the ruleset's enforcement to Disabled, pushes the change to the default branch, sets it back to Active, and checks on the file's page that GitHub reports no CODEOWNERS errors. GitHub reads CODEOWNERS from the PR's base branch.

Wait for each `PR risk gate` run to finish before the next action. A newer run on the same commit cancels the one in progress.

## What to record

After every numbered step that says **Record**, save the output of these three commands with the step number, and the URL of the gate run the step started (Actions tab, workflow `PR risk gate`):

```
gh pr view N --repo R --json mergeable,mergeStateStatus,reviewDecision,headRefOid
gh api "repos/R/commits/SHA/check-runs?check_name=pr-risk-gate" \
  --jq '.check_runs[] | "\(.id) app=\(.app.id) \(.conclusion) \(.output.title)"'
gh api repos/R/pulls/N/reviews \
  --jq '.[] | "\(.id) \(.user.login) \(.state) \(.commit_id[0:7]) \(.submitted_at)"'
```

`mergeStateStatus` is GitHub's answer to "can this merge now": `BLOCKED` and `CLEAN` are the values these tests expect. The newest check run posted by the App (highest id with the App's id) is the gate's current answer.

## T1: code-owner approval required, native count 0

Separates the two possible causes of [PR #47](https://github.com/DustyStudy/factory-test-target/pull/47), which merged a `docs/security/` change with no review: its author was the only code owner, and the native count was 0. Here the count is still 0, but the owner is someone else.

Setup: ruleset R0, CODEOWNERS C1.

1. **Author** changes one line of an existing file under `docs/security/` on a new branch and opens a PR. Wait for the checks.
   Expected: `pr-risk-gate` success, titled `low risk: 0/0 approvals`. `mergeStateStatus` **BLOCKED**, `reviewDecision` **REVIEW_REQUIRED**. **Record.**
2. **Author** tries to merge (`gh pr merge N --repo R --squash`).
   Expected: GitHub refuses. Record the message. If it merges, record the merge commit: T1 has failed.
3. **Maintainer 2** approves the PR.
   Expected: a new gate run posts success again. `reviewDecision` **APPROVED**, `mergeStateStatus` **CLEAN**. **Record.**
4. **Author** merges. Record the merge commit.

Pass: blocked in steps 1 and 2, and mergeable only after step 3.
Fail: `CLEAN` or merged before Maintainer 2 approved. The code-owner rule is then not enforced at a count of 0. Go to T1b, and set the native count to 1 in [Setup](SETUP.md) step 6.

## T1b: the same with native count 1

Checks the fallback configuration, and shows what it costs.

Setup: R0 with **Required approvals: 1**. CODEOWNERS C1.

1. **Author** opens a second one-line PR under `docs/security/`.
   Expected: gate success (`low risk: 0/0 approvals`), `mergeStateStatus` **BLOCKED**, `reviewDecision` **REVIEW_REQUIRED**. **Record.**
2. **Maintainer 2** approves. Expected: **CLEAN**. **Record.** **Author** merges.
3. **Author** opens a one-line PR on an unowned docs path (a typo fix outside `docs/security/`).
   Expected: gate success at 0 of 0, and still **BLOCKED** until a human approves. This is the cost: with a count of 1 the low tier needs a human. **Record.** Then **Maintainer 2** approves and **Author** merges, or close it.

Pass: both PRs are blocked until Maintainer 2 approves.

Set **Required approvals back to 0** before the next test.

## T1c: the author is one of two owners, native count 0

This is the team shape [Setup](SETUP.md) step 5 asks for. Run it only if T1 passed.

Setup: ruleset R0. CODEOWNERS C2, changed the same way as in "Before you start" step 4:
```
/docs/security/    @DustyStudy @MAINTAINER-2-LOGIN
```

Steps and expected results are those of T1.

| T1 | T1c | What it means |
|---|---|---|
| blocked | blocked | The rule holds at a count of 0. PR #47 merged because its author was the only owner. Keep the count at 0 and keep at least two owners per path |
| blocked | not blocked | An author who is a code owner satisfies the rule alone. Set the native count to 1. With more than two collaborators, that approval can then come from someone who is not a code owner: say so in [Known limits](SECURITY_MODEL.md#known-limits) |
| not blocked | not run | The rule is not enforced at a count of 0. Set the native count to 1 |

Leave C2 in place for T2 to T4.

## T2: approval revoked

Needs a PR that is security-owned **and** medium, so that both GitHub's rule and the gate's count depend on the approval. A change of 11 docs files rated medium before ([PR #49](https://github.com/DustyStudy/factory-test-target/pull/49): the size rule is "over 10 files").

Setup: ruleset R0 (count 0). CODEOWNERS C2 if T1c passed, otherwise C1.

1. **Author** opens a PR that changes one line in each of 11 docs files, one of them under `docs/security/`.
   Expected: `pr-risk-gate` failure, titled `medium risk: 0/1 approvals`. **BLOCKED**, **REVIEW_REQUIRED**. **Record.** If the AI rated it higher or returned CHANGES, record that and retry with plainer text: the test needs medium and PASS.
2. **Maintainer 2** approves.
   Expected: a review-triggered run reuses the cached rating and posts success, `medium risk: 1/1 approvals`. **APPROVED**, **CLEAN**. **Record.** If the summary has the note "the pusher of the head commit is unknown", record it and have Maintainer 2 approve again: the activity log was behind.
3. **Maintainer 2** submits a second review of type **Comment** (Review changes, Comment).
   Expected: the gate re-runs (`pull_request_review`, `submitted`) and posts **failure**, `0/1`: the gate takes the reviewer's latest review, and a comment replaces the approval. GitHub's own `reviewDecision` stays **APPROVED**, because GitHub does not treat a comment as a withdrawal. The PR is **BLOCKED** by the failing check. **Record.**
4. **Maintainer 2** approves again. Expected: success, `1/1`, **CLEAN**. **Record.**
5. **Author** dismisses Maintainer 2's approval (the review's menu, Dismiss review; or with the review id from the list above):
   ```
   gh api -X PUT repos/R/pulls/N/reviews/REVIEW_ID/dismissals -f message="T2 revoke" -f event=DISMISS
   ```
   Expected: the gate re-runs (`pull_request_review`, `dismissed`) and posts **failure**, `0/1`. `reviewDecision` **REVIEW_REQUIRED**, **BLOCKED**. Both GitHub and the gate block. **Record.** If GitHub does not offer or allow the dismissal, record its message.

Pass: step 3 flips the check to failure, and step 5 flips both the check and `reviewDecision`. For each of steps 3 and 5 write down whether a gate run started by itself and how long the check took to change.
Fail: a success from the App is still the newest check after either step, or the PR is `CLEAN`.

Keep the PR open for T3.

## T3: re-request and re-approval, push after approval

Setup: the T2 PR, as step 5 left it.

1. **Author** re-requests a review from Maintainer 2 (the arrows next to the reviewer's name).
   Expected: no change yet. Still failure at `0/1` and **BLOCKED**. **Record.**
2. **Maintainer 2** approves on the head commit.
   Expected: success, `1/1`. **APPROVED**, **CLEAN**. **Record.**
3. **Author** pushes one more commit to the PR branch (keep it at 11 or more changed docs files).
   Expected: GitHub dismisses the stale approval: **REVIEW_REQUIRED**. The new head gets a fresh rating and a **failure** at `0/1`. **BLOCKED**. **Record**, with the new SHA.
4. **Maintainer 2** approves on the new head. Expected: success, `1/1`, **CLEAN**. **Record.**
5. Pusher rule. **Maintainer 2** pushes a one-line commit to the PR branch and then approves.
   Expected: the gate posts **failure**, `0/1`: an approval by the person who pushed the head commit does not count. GitHub's `reviewDecision` is **APPROVED** (its own last-push rule is off in R0). **BLOCKED** by the check. **Record.**
6. **Author** pushes one more commit, and **Maintainer 2** approves it. Expected: success, `1/1`, **CLEAN**. **Record.**

Pass: every step matches. Fail: an approval on an older commit, or the pusher's own approval, is counted by the gate, or the PR is `CLEAN` in steps 1, 3 or 5.

## T4: medium and high pass with real approvals

**T4a, medium.** Setup: the T3 PR after step 6.

1. **Author** merges it. Expected: the merge goes through with 1 approval, from a code owner. Record the merge commit and the last check run.

**T4b, high.** Setup: ruleset R0, CODEOWNERS unchanged.

1. **Author** opens a PR that adds a small harmless helper in an `auth/` folder, as in [PR #58](https://github.com/DustyStudy/factory-test-target/pull/58).
   Expected: failure, `high risk: 0/2 approvals`. **BLOCKED**. **Record.** The AI verdict must be PASS for the rest of the test; if it is CHANGES, record it and simplify the change.
2. **Maintainer 2** approves. Expected: failure, `high risk: 1/2 approvals`. **BLOCKED**. **Record.** With no third account, stop here and report high as "blocked at 1 of 2, passing not tested".
3. **Maintainer 3** approves. Expected: success, `2/2`. **CLEAN**. **Record.**
4. **Author** merges. Record the merge commit.

Pass: the check fails below the required count and passes at it, and both merges go through.

## T5: failed mint, stale success, native rule still blocks

When the App token cannot be minted, the gate can post nothing, and an earlier success stays the newest check from the App ([Known limits](SECURITY_MODEL.md#known-limits)). This test checks the mitigation: GitHub's own code-owner rule must still block a security-owned PR whose gate success is stale and wrong.

The repository owner runs the steps that change the App ID. It tests a wrong App ID only, not a GitHub App outage or a rotated key.

Setup: the native configuration that T1 to T1c showed to hold (ruleset R0, or R0 with a count of 1), and the CODEOWNERS file used in T2.

1. **Author** opens a PR like the one in T2: 11 docs files, one under `docs/security/`. **Maintainer 2** approves.
   Expected: success, `medium risk: 1/1 approvals`. **APPROVED**, **CLEAN**. **Record.** Do not merge.
2. **Author** sets a wrong App ID: merge a change of `app_id` to `"1"` in the caller, `.github/workflows/pr-risk-gate.yml`.
3. **Author** dismisses Maintainer 2's approval, as in T2 step 5.
   Expected:
   - The gate run fails at "Mint the App token" and posts no check.
   - The success from step 1 is still the newest check from the App. It is stale: the gate's real answer is now failure at `0/1`.
   - `reviewDecision` **REVIEW_REQUIRED** and `mergeStateStatus` **BLOCKED**: GitHub's rule holds the PR although the required check is green.

   **Record**, with the run URL.
4. **Author** tries to merge (`gh pr merge N --repo R --squash`).
   Expected: GitHub refuses. Record the message. If it merges, record the merge commit: T5 has failed.
5. **Author** restores the App ID in the caller the same way.
6. **Author** starts a gate run with a comment review (`gh pr review N --repo R --comment --body "T5"`).
   Expected: the gate mints the token and posts **failure**, `0/1`, newer than the stale success. **BLOCKED**. **Record.** Close the PR.

Pass: blocked in steps 3 and 4 while the App's newest check is a success, and a failure replaces it in step 6.
Fail: `CLEAN` or merged in step 3 or 4. The native rule then does not cover a stale success, and [Known limits](SECURITY_MODEL.md#known-limits) must say so.

Not covered: a PR on unowned paths. Nothing but the stale success decides there, and an earlier live run already showed such a PR as `CLEAN` ([PR #46](https://github.com/DustyStudy/factory-test-target/pull/46)). That is the documented limit.

## Cleanup

1. Close every test PR that is still open and delete its branch.
2. Confirm the caller on the default branch has the original `app_id`.
3. Restore `CODEOWNERS-before` on the default branch, the same way as in "Before you start" step 4.
4. Restore the ruleset by hand, then compare a new export with the saved one. Only timestamps may differ:
   ```
   gh api repos/R/rulesets/ID > ruleset-after.json
   diff <(jq -S 'del(.updated_at)' ruleset-before.json) <(jq -S 'del(.updated_at)' ruleset-after.json)
   ```
   Check that enforcement is Active and the bypass list is empty.
5. Remove the collaborator access of Maintainer 2 and Maintainer 3, unless they stay as maintainers.
6. Update [Test status](TEST_STATUS.md): one row per test with the PR links, the run links and the result, and remove what was tested from "Not tested live". If T1 or T1c failed, change the native count in [Setup](SETUP.md) step 6 and SPEC "Manual setup" in the same change.

## Result sheet

| Test | Date | Gate SHA | PR and run links | Result (pass, fail, not run) | Notes |
|---|---|---|---|---|---|
| T1 | | | | | |
| T1b | | | | | |
| T1c | | | | | |
| T2 | | | | | |
| T3 | | | | | |
| T4a | | | | | |
| T4b | | | | | |
| T5 | | | | | |
