---
name: verify
description: Check a change to pr-risk-gate by rating throwaway pull requests and running the gate against a fake GitHub, with one change that must pass and one that must be blocked. Use after changing anything under scripts/, policy/, prompts/ or .github/workflows/pr-gate.yml, before opening a PR.
---

# Verify a change

Run the part that changed and show the real output and exit codes. Both sides matter: a change that must pass, and one that must be refused or must fail closed.

Run from the repo root in one shell, on Linux or in Git Bash (use `python` if `python3` is missing). Needs Python 3, git and jq. Nothing here writes to GitHub or calls the Claude API. Only the last section reads from PyPI.

## Rules (`risk.py`, `policy/`)

Make a throwaway repo with one branch per kind of pull request.

```bash
R=$PWD; t=$(mktemp -d); git init -q -b main "$t/pr"; cd "$t/pr"
git config user.email v@example.com; git config user.name verify; git config core.autocrlf false
save() { git add -A; git commit -qm "$1"; }
branch() { git checkout -q -b "$1" main; }
mkdir -p tests; echo hello > README.md; echo 'def test_a(): assert True' > tests/test_a.py; save base
branch typo;     echo 'hello world' > README.md; save typo
branch workflow; mkdir -p .github/workflows; echo 'on: push' > .github/workflows/x.yml; save workflow
branch secret;   echo "key = AKIA$(printf 'Q%.0s' {1..16})" > config.txt; save secret
branch untested; git rm -qr tests; save untested
git checkout -q main
rate() { python3 "$R/scripts/risk.py" --policy "$R/policy/policy.json" --base main --head "$1"; echo "exit $?"; }
rate typo       # "risk": "low", no reasons, exit 0
rate workflow   # high, CI or workflow file, exit 0
rate secret     # high, possible secret in config.txt:1, exit 0
rate untested   # high, deleted test file, exit 0
rate no-such    # "unable to rate the diff", exit 1
```

## AI rating (`ai_rate.sh`, `prompts/`)

A fake `claude` stands in for the model. Without a usable reply the script must answer `high` and `CHANGES`.

```bash
mkdir "$t/bin"
cat > "$t/bin/claude" <<'EOS'
#!/usr/bin/env bash
cat >/dev/null
printf '%s\n' "$FAKE_REPLY"
EOS
chmod +x "$t/bin/claude"
git diff main...typo > "$t/pr.diff"
ai() { env -u DEPENDABOT -u HASHES_VERIFIED PATH="$t/bin:$PATH" DIFF_FILE="$t/pr.diff" ANTHROPIC_API_KEY="$1" FAKE_REPLY="$2" bash "$R/scripts/ai_rate.sh" 2>/dev/null; echo "exit $?"; }
good='{"is_error":false,"subtype":"success","structured_output":{"risk":"low","verdict":"PASS","reason":"typo"}}'
ai fake "$good"                     # risk low, verdict PASS, exit 0
ai fake 'not json'                  # high, CHANGES, "no valid reply", exit 0
ai fake "${good/PASS/MAJOR}"        # high, CHANGES, "invalid rating": MAJOR is only for version bumps, exit 0
ai ''   "$good"                     # high, CHANGES, "no key", exit 0
```

This does not show how well the model rates. For a prompt change, say so: [docs/AI_RATING_EVAL.md](../../../docs/AI_RATING_EVAL.md) describes the paid, hand-run eval.

## Gate (`gate.py`)

The real `gate.py` runs with its one GitHub function replaced, so no `gh` call is made. It combines the rules' rating with an AI verdict you choose, as the workflow does.

```bash
cat > "$t/fakegate.py" <<'EOS'
import json, os, sys
sys.path.insert(0, os.environ["GATE"])
import gate

head, names = os.environ["HEAD"], os.environ.get("APPROVERS", "").split()
pr = {"number": 1, "state": "open", "user": {"login": "author", "type": "User"},
      "head": {"sha": head, "ref": "change"}, "base": {"ref": "main"}}

def fake(args, body=None):
    if "POST" in args:
        print("would post:", json.loads(body).get("conclusion"))
        return [{}]
    path = args[-1]
    if path.endswith("/pulls/1"): return [pr]
    if "pulls?state=open" in path: return [[pr]]
    if "/reviews" in path:
        return [[{"user": {"login": n, "type": "User"}, "state": "APPROVED", "commit_id": head,
                  "author_association": "MEMBER"} for n in names]]
    if path.endswith("/commits/" + head): return [{"author": {"login": "author"}}]
    if "/activity?" in path: return [[{"after": head, "actor": {"login": "author", "type": "User"}}]]
    if path.endswith("/permission"): return [{"permission": "write"}]
    raise ValueError("no fake answer for " + path)

gate.gh_api = fake
sys.exit(gate.main(sys.argv[1:]))
EOS
run_gate() {  # run_gate <branch> <AI verdict> [approvers]
  export GATE="$R/scripts" HEAD=$(git rev-parse "$1")
  mb=$(python3 "$R/scripts/gate.py" merge-base --repo-dir . --base-sha "$(git rev-parse main)" --head-sha "$HEAD")
  rate "$1" | head -1 > "$t/det.json"
  jq -n --slurpfile d "$t/det.json" --arg v "$2" '{deterministic: $d[0], ai: {risk: "low", verdict: $v, reason: "test"}}' > "$t/rating.json"
  APPROVERS="${3:-}" python3 "$t/fakegate.py" run --repo o/r --pr 1 --head-sha "$HEAD" --app-id 1 --base-ref main \
    --merge-base "$mb" --policy "$R/policy/policy.json" --rating "$t/rating.json"
  echo "exit $?"
}
run_gate typo PASS                      # success, "PASS: low risk: 0/0 approvals", exit 0
run_gate typo CHANGES                   # failure, "FAIL: low risk: 0/0 approvals", exit 1
run_gate workflow PASS                  # failure, high risk 0/2, exit 1
run_gate workflow PASS 'ann bob'        # success, high risk 2/2, exit 0
run_gate workflow PASS 'ann author'     # failure, 1/2: the author's approval does not count, exit 1
echo '{}' > "$t/rating.json"    # a rating file with nothing in it, for the last PR
python3 "$t/fakegate.py" run --repo o/r --pr 1 --head-sha "$HEAD" --app-id 1 --base-ref main --merge-base "$mb" \
  --policy "$R/policy/policy.json" --rating "$t/rating.json"; echo "exit $?"   # bad rating: "gate error", failure posted, exit 1
cd "$R"
```

If `gate.py` starts calling another endpoint, the fake raises and the gate fails: add the answer to the fake.

## Package hashes (`hashes.py`)

Reads pypi.org, no key.

```bash
h="$t/hashes"; git init -q -b main "$h"; cd "$h"
git config user.email v@example.com; git config user.name verify; git config core.autocrlf false
echo '# deps' > requirements.txt; git add -A; git commit -qm base
pin() { git checkout -q -B change main; printf '%s\n' "$1" > requirements.txt; git commit -qam change
        python3 "$R/scripts/hashes.py" --repo-dir . --base main --head change; echo "exit $?"; }
pin "$(grep '^ruff' "$R/requirements-dev.txt")"                   # true, exit 0 (needs the network)
pin "ruff==0.16.9 --hash=sha256:$(printf '0%.0s' {1..64})"        # false: not a published hash, exit 0
pin 'ruff'                                                        # false: not pinned, exit 0
cd "$R"
```

## Not checked here

- The workflow itself (App token, checkouts, environment secrets, egress rules) runs only on GitHub. CI checks it with `zizmor` and the lint job; say in the PR if it was not run live ([docs/TEST_STATUS.md](../../../docs/TEST_STATUS.md)).
- The real model's answers, and GitHub's real API responses.
- Gitleaks, zizmor and Trivy: their CI jobs.

## Report

Finish with `bash scripts/check.sh` (unit tests, shellcheck, ruff; needs `shellcheck` and `ruff` on PATH; the ruff pin in `requirements-dev.txt` installs on Linux only). Give the commands, their output and exit codes, and name anything you did not run.
