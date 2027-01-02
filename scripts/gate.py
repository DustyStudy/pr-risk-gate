"""pr-risk-gate: count approvals, read the rating cache, post the required check run. See SPEC.md."""
import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
from urllib.parse import quote

RANKS = ("low", "medium", "high")
MARKER_RE = re.compile(r"<!-- pr-risk-gate-rating: (.*?) -->")
HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_POLICY = os.path.join(HERE, "..", "policy", "policy.json")
# gate.py picks the prompt, the workflow writes the diff, and the lock file pins the CLI.
RATER_FILES = ("risk.py", "ai_rate.sh", "hashes.py", "gate.py", os.path.join("..", ".github", "workflows", "pr-gate.yml"),
               os.path.join("..", ".github", "claude-code", "package-lock.json"),
               *(os.path.join("..", "prompts", f) for f in ("risk.md", "dependabot.md", "hashes.md")))
# How ai_rate.sh starts the reason when it got no answer: a passing fault, so the rating is not cached.
AI_NO_ANSWER = ("AI rating unavailable", "AI rating disabled")
DEPENDABOT = "dependabot[bot]"
TEXT_LIMIT = 65535  # GitHub cap on check run output.summary and output.text
HUMAN_ASSOCIATIONS = ("OWNER", "MEMBER", "COLLABORATOR")
# How risk.py starts the reasons that Claude's PASS never covers.
NOT_FOR_AI = ("possible secret in ", "submodule pointer changed: ", "Git LFS pointer changed: ",
              "changed and undone inside the PR: ", "hidden Unicode control character in ",
              "symlink that leaves the repository: ", "text or binary file under a name of another type: ")
DEFAULT_CHECK_NAME = "pr-risk-gate"  # used when the policy file cannot be read; matches policy.check_name
WRITE_PERMISSIONS = ("admin", "maintain", "write")
# What gh_api itself raises: gh failed, gh missing, or output that is not JSON.
GH_ERRORS = (subprocess.CalledProcessError, OSError, ValueError)


# ---- pure functions (no I/O) ----

def max_rank(*risks):
    """Highest of the given risks. Unknown value -> ValueError (fail closed)."""
    return max(risks, key=RANKS.index)


def approvers_from_reviews(reviews, head_sha, author):
    """Human logins whose latest submitted review is APPROVED on head_sha, excluding the PR author."""
    latest = {}
    for r in sorted(reviews, key=lambda r: r.get("submitted_at") or ""):
        login = (r.get("user") or {}).get("login")
        # SPEC rule 7: the latest submitted review decides, so a later COMMENTED drops an approval.
        # PENDING is unsubmitted and never counts.
        if login and r.get("state") != "PENDING":
            latest[login.lower()] = r
    return {
        r["user"]["login"]
        for key, r in latest.items()
        if r.get("state") == "APPROVED" and r.get("commit_id") == head_sha and key != author.lower()
        # Missing type or association -> not counted (fail closed).
        and r["user"].get("type") not in (None, "Bot") and r.get("author_association") in HUMAN_ASSOCIATIONS
    }


def commit_logins(commit):
    """Lowercased GitHub logins of a commit's author and committer (either may be missing)."""
    return {(commit.get(k) or {}).get("login", "").lower() for k in ("author", "committer")} - {""}


def head_pushers(activity, head_sha):
    """Lowercased logins that moved the PR branch to head_sha (repository activity entries), or None if unknown.

    GitHub's own "approval of the most recent reviewable push" excludes the pusher. Commit author and committer
    are set by the pusher, so the activity log is the only reliable source. An entry without an actor -> unknown.
    """
    logins = {((a.get("actor") or {}).get("login") or "").lower() for a in activity if a.get("after") == head_sha}
    return None if not logins or "" in logins else logins


def pushed_by_other_bot(activity, head_sha):
    """True if anyone but a person or Dependabot moved the PR branch to head_sha. An actor without a type counts as a bot.

    Any writer can push through a workflow token or another App, so the log then does not name whose code it is.
    A deploy key or a personal token shows as the person it belongs to and cannot be told apart (README, Known limits).
    """
    actors = [a.get("actor") or {} for a in activity if a.get("after") == head_sha]
    return any(a.get("type") != "User" and a.get("login") != DEPENDABOT for a in actors)


def with_write_access(logins, permission_of):
    """Logins for which permission_of(login) is write or higher. A failed lookup -> not counted."""
    ok = set()
    for login in sorted(logins):
        try:
            if permission_of(login) in WRITE_PERMISSIONS:
                ok.add(login)
        # One bad lookup (gh error or unexpected response shape) drops that login only; it never adds an approval.
        except (*GH_ERRORS, LookupError, TypeError) as e:
            print(f"permission lookup failed for {login}: {_cause(e)}", file=sys.stderr)
    return ok


def may_write(login, permission_of):
    """False only when the lookup says login has no write access. A failed lookup -> True, so an objection holds."""
    try:
        return permission_of(login) in WRITE_PERMISSIONS
    except (*GH_ERRORS, LookupError, TypeError) as e:
        print(f"permission lookup failed for {login}: {_cause(e)}", file=sys.stderr)
        return True


def ai_verdict(rating):
    """PASS or MAJOR only for the exact string; missing or any other value -> CHANGES (fail closed)."""
    verdict = rating["ai"].get("verdict")
    return verdict if verdict in ("PASS", "MAJOR") else "CHANGES"


def ai_may_approve(rating, final, ai_approves):
    """True when Claude's verdict can count as a review here: final is at or below the ai_approves tier.

    Never for a possible secret: a merge publishes it, and a PASS cannot take that back. Nor for content
    that is not in the diff (a submodule or LFS pointer, an undone change), because Claude has not seen it.
    Nor for hidden characters: the text that is shown is not what runs, and they can carry instructions to Claude.
    """
    return (ai_approves != "none" and RANKS.index(final) <= RANKS.index(ai_approves)
            and not any(str(r).startswith(NOT_FOR_AI) for r in rating["deterministic"].get("reasons") or []))


def ai_covers(rating, final, ai_approves):
    """True when Claude's PASS stands in for the human approvals. A MAJOR never does."""
    return ai_verdict(rating) == "PASS" and ai_may_approve(rating, final, ai_approves)


def ai_dismissed(reviews, head_sha, app_login):
    """True when the App's own review of head_sha was dismissed: it must not approve that commit again."""
    return any((r.get("user") or {}).get("login") == app_login and r.get("commit_id") == head_sha
               and r.get("state") == "DISMISSED" for r in reviews)


def objectors(reviews):
    """Human logins whose latest approve, request-changes or dismissed review is not an approval, on any commit.

    A comment or a push does not clear a request for changes. A dismissed review counts too: the PR author can
    dismiss one, and the API does not say what it was. No association filter: the caller checks write access.
    """
    latest = {}
    for r in sorted(reviews, key=lambda r: r.get("submitted_at") or ""):
        user = r.get("user") or {}
        if (user.get("login") and user.get("type") != "Bot"
                and r.get("state") in ("APPROVED", "CHANGES_REQUESTED", "DISMISSED")):
            latest[user["login"].lower()] = r["state"]
    return {login for login, state in latest.items() if state != "APPROVED"}


def failures(rating, approvals_count, required):
    """The unmet conditions, as shown in the check output. Empty -> the check passes."""
    return [
        *(["AI review: CHANGES"] if ai_verdict(rating) == "CHANGES" else []),
        *([f"approvals {approvals_count} of {required} required"] if approvals_count < required else []),
    ]


def decide(rating, approvals_count, policy, ai_approves="none", extra=0):
    """-> (passed, final, required). Passes iff the AI verdict is not CHANGES and the approvals are met.

    Up to the ai_approves tier, a PASS is the approval, so no human one is required.
    A MAJOR always needs a person: one where Claude may approve the rest, else the policy's count and at least one.
    extra is added on a tier that needs human approvals.
    """
    final = max_rank(rating["deterministic"]["risk"], rating["ai"]["risk"])
    required = 0 if ai_covers(rating, final, ai_approves) else policy["approvals"][final]
    if ai_verdict(rating) == "MAJOR":
        required = 1 if ai_may_approve(rating, final, ai_approves) else max(1, required)
    if required:
        required += extra
    return not failures(rating, approvals_count, required), final, required


def _code(text):
    # Reasons carry PR-controlled text (file names, AI output): render inert, one line, bounded.
    return "`" + " ".join(str(text).replace("`", "'").split())[:300] + "`"


def rater_digest():
    """sha256 of the code and prompt that produce a rating. A missing file raises OSError (cache miss or gate error)."""
    h = hashlib.sha256()
    for f in RATER_FILES:
        with open(os.path.join(HERE, f), "rb") as fh:
            h.update(fh.read())
    return h.hexdigest()


def policy_id(policy, rater=None):
    """Short fingerprint of the policy and the rating code, so a rating made by another gate version is not reused."""
    blob = json.dumps(policy, sort_keys=True) + (rater if rater is not None else rater_digest())
    return hashlib.sha256(blob.encode()).hexdigest()[:16]


# shortcut: also hides long hex SHAs and misses short secrets; upgrade only if a real leak gets past it.
LONG_TOKEN = re.compile(r"[A-Za-z0-9_+/=-]{32,}")


def redact(text, policy):
    """text with every policy secret pattern and every long opaque token replaced by [redacted].

    With what is attached to it: a pattern can stop at a token's prefix, and the rest is then too short to be a long token.
    """
    for p in policy.get("secret_patterns") or []:
        text = re.sub(p["regex"], "[redacted]", text)
    return re.sub(r"\[redacted\][A-Za-z0-9_+/=-]+", "[redacted]", LONG_TOKEN.sub("[redacted]", text))


def rating_marker(rating, **binding):
    """The rating as an HTML comment for the next run, always within TEXT_LIMIT: one that is not stored can be re-rolled.

    Long or many reasons are cut. The prefixes in NOT_FOR_AI are shorter than any cut, and one such reason is always kept.
    """
    reasons = [str(r) for r in rating["deterministic"].get("reasons") or []]
    if len(reasons) > 50:
        unseen = next((r for r in reasons if r.startswith(NOT_FOR_AI)), reasons[0])
        reasons = [unseen, *reasons[:48], f"and {len(reasons) - 48} more"]
    for cut in (300, 60):
        short = {**rating, **binding,
                 "deterministic": {**rating["deterministic"], "reasons": [r[:cut] for r in reasons]},
                 "ai": {**rating["ai"], "reason": str(rating["ai"].get("reason") or "")[:cut]}}
        # Escape < and > so rating text cannot close the HTML comment; still valid JSON.
        compact = json.dumps(short, separators=(",", ":")).replace("<", "\\u003c").replace(">", "\\u003e")
        marker = f"<!-- pr-risk-gate-rating: {compact} -->"
        if len(marker) <= TEXT_LIMIT:
            break
    return marker


def build_check_payload(policy, pr, head_sha, rating, approvers, passed, final, required, notes=(), *, merge_base):
    # The AI reason is free text and can quote a secret from the diff (R3): redact it for the summary and the marker.
    if rating["ai"].get("reason"):
        rating = {**rating, "ai": {**rating["ai"], "reason": redact(rating["ai"]["reason"], policy)}}
    reasons = list(rating["deterministic"].get("reasons") or [])
    if rating["ai"].get("reason"):
        reasons.append("AI: " + rating["ai"]["reason"])
    shown = reasons[:50]
    lines = [
        f"**Final risk:** {final} (deterministic: {rating['deterministic']['risk']}, AI: {rating['ai']['risk']})",
        f"**AI review:** {ai_verdict(rating)}",
        f"**Approvals:** {len(approvers)} of {required} required on `{head_sha}`",
        *([] if passed else ["**Failed:** " + ("; ".join(failures(rating, len(approvers), required)) or "see gate log")]),
        *[f"**Note:** {_code(n)}" for n in notes],
        "",
        "**Reasons:**",
        *([f"- {_code(r)}" for r in shown] or ["- none"]),
        *([f"- and {len(reasons) - len(shown)} more"] if len(reasons) > len(shown) else []),
        "",
        "**Approvers:** " + (", ".join(_code(a) for a in sorted(approvers)) or "none"),
    ]
    # "pr" binds the cached rating to one PR: the same SHA can be the head of several PRs.
    # "policy" binds it to the policy it was rated under: a gate upgrade re-rates open PRs.
    # "base" binds it to the merge base the diff was taken from: a base that moves under the PR re-rates it.
    marker = rating_marker(rating, pr=pr, policy=policy_id(policy), base=merge_base)
    return {
        "name": policy["check_name"],
        "head_sha": head_sha,
        "status": "completed",
        "conclusion": "success" if passed else "failure",
        "output": {
            "title": f"{final} risk: {len(approvers)}/{required} approvals",
            "summary": "\n".join(lines)[:TEXT_LIMIT],
            # No answer from the AI: no marker, so a re-run asks again.
            "text": ("AI gave no rating, so it is not cached" if str(rating["ai"].get("reason")).startswith(AI_NO_ANSWER)
                     else marker),
        },
    }


def parse_marker(text):
    """Rating dict from a check run's output.text, or None."""
    m = MARKER_RE.search(text) if isinstance(text, str) else None
    if not m:
        return None
    try:
        rating = json.loads(m.group(1))
        # A rating cached before the verdict existed has none: a miss, so the PR is re-rated.
        if (rating["deterministic"]["risk"] in RANKS and rating["ai"]["risk"] in RANKS
                and isinstance(rating["ai"]["verdict"], str)):
            return rating
    except (ValueError, KeyError, TypeError):
        pass
    return None


def is_dependabot(pr, commits, activity, head_sha, adds_nothing=lambda commit: False):
    """True only if Dependabot opened the PR, and wrote and pushed every commit in it, each with a verified signature.

    A merge on top of one of these commits is skipped, whoever pushed it, when adds_nothing(commit) proves that it only
    brings in the default branch ("Update branch").

    The signature is not enough: a squash merge of a Dependabot PR into another branch gives a commit that GitHub
    signs with Dependabot as its author, whoever edited the PR before. The activity log names who really pushed.
    activity is newest first, as the API returns it.
    """
    shas = {c.get("sha") for c in commits}
    merges = {c["sha"] for c in commits
              if len(c.get("parents") or []) == 2 and c["parents"][0]["sha"] in shas and adds_nothing(c)}
    own = [c for c in commits if c.get("sha") not in merges]
    return (
        # Every commit of its own, not only the head: one with no push in the log came from somewhere else.
        bool(own) and all(head_pushers(activity, c.get("sha")) == {DEPENDABOT} for c in own)
        # And its newest push: a merge on top could otherwise bring back a commit that Dependabot has replaced.
        and next((a.get("after") for a in activity if (a.get("actor") or {}).get("login") == DEPENDABOT), None) == own[-1]["sha"]
        and (pr.get("user") or {}).get("login") == DEPENDABOT and pr["user"].get("type") == "Bot"
        and (pr.get("head") or {}).get("sha") == head_sha
        # The list is oldest first and stops at 250 commits, so a longer PR does not end on the head commit.
        and bool(commits) and commits[-1].get("sha") == head_sha
        and all((c.get("author") or {}).get("login") == DEPENDABOT
                and (c.get("committer") or {}).get("login") == "web-flow"
                and ((c.get("commit") or {}).get("verification") or {}).get("verified") is True for c in own)
    )


def already_merged(prs, open_prs, head_sha, base_ref, repo):
    """True if one of prs merged this commit into base_ref of repo: nothing is left to gate, and a failing check would be false.

    Not while the commit heads an open PR: the older success on it must not stand there. After a squash merge that PR
    can still bring the change in again.
    """
    return (any(p.get("merged_at") and (p.get("head") or {}).get("sha") == head_sha
                and (p.get("base") or {}).get("ref") == base_ref
                # In a fork, the PRs of a commit include those of the repo it was forked from.
                and p["base"]["repo"]["full_name"] == repo for p in prs)
            and not any(p["head"]["sha"] == head_sha for p in open_prs))


def shared_commit_failure(open_prs, head_sha, number):
    """Failure reason when head_sha is also the head of an open PR other than this one (SPEC rule 9), else None."""
    others = [p["number"] for p in open_prs if p["head"]["sha"] == head_sha and p["number"] != number]
    return f"commit is the head of {len(others) + 1} open PRs" if others else None


# ---- I/O ----

class GateFailure(Exception):
    """A gate rule failed (not an API or parse error)."""


def _cause(e):
    if isinstance(e, GateFailure):
        return str(e)
    if isinstance(e, subprocess.CalledProcessError):
        return f"gh api failed: {(e.stderr or '').strip()}"
    return f"{type(e).__name__}: {e}"


def gh_api(args, body=None):
    """Run `gh api`; return the list of JSON documents printed (one per page with --paginate)."""
    out = subprocess.run(
        ["gh", "api", *args], input=body, capture_output=True, text=True, encoding="utf-8", check=True
    ).stdout.strip()
    dec, pages = json.JSONDecoder(), []
    while out:
        doc, end = dec.raw_decode(out)
        pages.append(doc)
        out = out[end:].lstrip()
    return pages


def list_open_prs(repo):
    """Every open PR. Asking for the PRs of one commit (commits/SHA/pulls) leaves out open PRs from forks."""
    pages = gh_api(["--paginate", f"repos/{repo}/pulls?state=open&per_page=100"])
    if not pages or not all(isinstance(page, list) for page in pages):  # must not read as "no open PRs"
        raise ValueError("unexpected answer to the open PR list")
    return [p for page in pages for p in page]


def merge_adds_nothing(repo_dir, commit, base_sha):
    """True if commit merges a default-branch commit and its files are exactly what git makes of that merge.

    A conflict, an edit made in the merge, or a second parent that is not on the default branch -> False.
    """
    def git(*args):
        return subprocess.run(["git", "-C", repo_dir, *args], check=False, capture_output=True, text=True, encoding="utf-8")

    ours, theirs = (p["sha"] for p in commit["parents"])
    if git("merge-base", "--is-ancestor", theirs, base_sha).returncode != 0:
        return False
    merged, actual = git("merge-tree", "--write-tree", ours, theirs), git("rev-parse", "--verify", commit["sha"] + "^{tree}")
    return merged.returncode == 0 and actual.returncode == 0 and merged.stdout == actual.stdout != ""


def rated_merge_base(repo_dir, base_sha, head_sha):
    """The merge base the rated diff (base...head) starts from. GateFailure if merging can land what that diff leaves out.

    With several merge bases git picks one for the diff, but the merge uses them all. And a merge follows renames made on
    the default branch, so an edit can land on another path than the one that was rated.
    """
    def git(*args, ok=(0,)):
        r = subprocess.run(["git", "-C", repo_dir, *args], check=False, capture_output=True)
        if r.returncode not in ok:
            raise subprocess.CalledProcessError(r.returncode, "git", stderr=r.stderr.decode("utf-8", "replace"))
        return r

    def changed(a, b):
        out = git("diff", "--name-only", "-z", "--no-renames", "--no-ext-diff", "--ignore-submodules=none", a, b, "--").stdout
        return set(out.split(b"\0")) - {b""}

    bases = git("merge-base", "--all", base_sha, head_sha, ok=(0, 1)).stdout.decode().split()
    if len(bases) != 1:
        raise GateFailure(f"the PR has {len(bases)} merge bases with the default branch: merge the default branch into it")
    merged = git("merge-tree", "--write-tree", base_sha, head_sha, ok=(0, 1))
    if merged.returncode:
        raise GateFailure("the PR conflicts with the default branch: merge the default branch into it")
    if not changed(base_sha, merged.stdout.decode().strip()) <= changed(bases[0], head_sha):
        raise GateFailure("merging changes files that the PR's diff does not show: merge the default branch into it")
    return bases[0]


def load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def cmd_cache_get(args):
    try:
        policy = load_json(args.policy)
        name = policy["check_name"]
        pages = gh_api(["--paginate", f"repos/{args.repo}/commits/{args.sha}/check-runs?check_name={quote(name, safe='')}&filter=all&per_page=100"])
        # SPEC rule 9: only the App's own check runs are trusted; a run without app never matches.
        runs = [r for p in pages for r in p["check_runs"]
                if r["name"] == name and (r.get("app") or {}).get("id") == args.app_id]
        # The newest one that holds this rating, not the newest of all: a later failure without a rating (a second PR
        # on the commit, say) would otherwise let the author ask Claude again until it passes.
        for run in sorted(runs, key=lambda r: r["id"], reverse=True):
            rating = parse_marker((run.get("output") or {}).get("text"))
            if rating and ((rating.pop("pr", None), rating.pop("policy", None), rating.pop("base", None))
                           == (args.pr, policy_id(policy), args.merge_base)):
                print(json.dumps(rating, separators=(",", ":")))
                break
    # Cache miss by contract: nothing on stdout, exit 0, caller re-rates.
    # Covers an unreadable policy, a gh error and a response of an unexpected shape.
    except (*GH_ERRORS, LookupError, TypeError, AttributeError) as e:
        print(f"rating cache miss: {_cause(e)}", file=sys.stderr)
    return 0


def cmd_merge_base(args):
    try:
        print(rated_merge_base(args.repo_dir, args.base_sha, args.head_sha))
        return 0
    except (GateFailure, OSError, subprocess.CalledProcessError) as e:
        cause = e if isinstance(e, GateFailure) else (getattr(e, "stderr", "") or type(e).__name__).strip()
        print(f"::error::pr-risk-gate: {cause}", file=sys.stderr)
        return 1


def cmd_dependabot(args):
    try:
        pr = gh_api([f"repos/{args.repo}/pulls/{args.pr}"])[0]
        pages = gh_api(["--paginate", f"repos/{args.repo}/pulls/{args.pr}/commits?per_page=100"])
        ref = quote(f"refs/heads/{pr['head']['ref']}", safe="")
        activity = gh_api(["--paginate", f"repos/{args.repo}/activity?ref={ref}&per_page=100"])
        result = is_dependabot(pr, [c for p in pages for c in p], [a for p in activity for a in p], args.sha,
                               lambda commit: merge_adds_nothing(args.repo_dir, commit, args.base_sha))
    # Unknown -> an ordinary PR, which gets the stricter prompt.
    except (*GH_ERRORS, LookupError, TypeError, AttributeError) as e:
        print(f"Dependabot lookup failed: {_cause(e)}", file=sys.stderr)
        result = False
    print("true" if result else "false")
    return 0


def cmd_is_merged(args):
    # No error handling: a failed lookup must fail the step, and the job then posts a failing check.
    prs = [p for page in gh_api(["--paginate", f"repos/{args.repo}/commits/{args.sha}/pulls?per_page=100"]) for p in page]
    print("true" if already_merged(prs, list_open_prs(args.repo), args.sha, args.base_ref, args.repo) else "false")
    return 0


def cmd_run(args):
    try:  # resolve the name first so the failure check below can always be posted
        check_name = load_json(args.policy)["check_name"]
    except (OSError, ValueError, LookupError, TypeError):  # unreadable, not JSON, no such key, not an object
        check_name = DEFAULT_CHECK_NAME
    try:
        pr = gh_api([f"repos/{args.repo}/pulls/{args.pr}"])[0]
        open_prs = list_open_prs(args.repo)
        if already_merged([pr], open_prs, args.head_sha, args.base_ref, args.repo):
            print("the PR is already merged: no check posted")
            return 0
        if pr.get("state") != "open" or (pr.get("head") or {}).get("sha") != args.head_sha:
            raise GateFailure("PR moved or closed")
        author = pr["user"]["login"]
        head_ref = (pr.get("head") or {}).get("ref")
        base = (pr.get("base") or {}).get("ref")
        if base != args.base_ref:  # a pass here must not be reusable for a PR into another base
            raise GateFailure(f"PR targets {base}, not the default branch")
        reason = shared_commit_failure(open_prs, args.head_sha, args.pr)
        if reason:
            raise GateFailure(reason)
        policy, rating = load_json(args.policy), load_json(args.rating)
        pages = gh_api(["--paginate", f"repos/{args.repo}/pulls/{args.pr}/reviews?per_page=100"])
        reviews = [r for p in pages for r in p]
        approvers = approvers_from_reviews(reviews, args.head_sha, author)
        # Whoever authored or committed the head commit never approves it.
        pushers = commit_logins(gh_api([f"repos/{args.repo}/commits/{args.head_sha}"])[0])
        candidates = {a for a in approvers if a.lower() not in pushers}
        notes, extra = [], 0
        if candidates:
            # Whoever pushed the head commit never approves it either (GitHub's last-push rule, enforced here
            # so a low-risk PR can still need no human). Unknown pusher -> no approval counts (fail closed).
            pushed_by = None
            try:
                if head_ref:
                    ref = quote(f"refs/heads/{head_ref}", safe="")
                    pages = gh_api(["--paginate", f"repos/{args.repo}/activity?ref={ref}&per_page=100"])
                    activity = [a for p in pages for a in p]
                    pushed_by = head_pushers(activity, args.head_sha)
            except (*GH_ERRORS, LookupError, TypeError, AttributeError) as e:
                print(f"push activity lookup failed: {_cause(e)}", file=sys.stderr)
            if pushed_by is None:
                candidates = set()
                notes.append("the pusher of the head commit is unknown, so no approval counts")
            else:
                candidates = {a for a in candidates if a.lower() not in pushed_by}
                if pushed_by_other_bot(activity, args.head_sha):
                    extra = 1
                    notes.append("a bot pushed the head commit, so one of the approvers may be its author: "
                                 "one more approval is needed wherever a person must approve")
        # Needs the App's Metadata read permission. `.permission` is the legacy level:
        # maintain is reported as write and triage as read.
        def permission_of(login):
            return gh_api([f"repos/{args.repo}/collaborators/{quote(login, safe='')}/permission"])[0]["permission"]

        approvers = with_write_access(candidates, permission_of)
        ai_approves, app_login = args.ai_approves, f"{args.app_slug}[bot]"
        if ai_approves != "none":
            if not args.app_slug:  # without it the App's own review is not recognised, and each one re-runs the gate
                raise GateFailure("--ai-approves needs --app-slug")
            objection = None
            if ai_dismissed(reviews, args.head_sha, app_login):
                objection = "Claude's approval of this commit was dismissed, so it does not approve again before a new push"
            elif any(may_write(login, permission_of) for login in sorted(objectors(reviews))):
                objection = "a reviewer's request for changes, or a dismissed review, is open, so Claude does not approve"
            if objection:
                ai_approves = "none"
                notes.append(objection)
        passed, final, required = decide(rating, len(approvers), policy, ai_approves, extra)
        if ai_verdict(rating) == "MAJOR":
            notes.append("a new major version: read the release notes, then approve this PR")
        if ai_covers(rating, final, ai_approves):
            notes.append(f"approved by Claude (it may approve up to {ai_approves} risk)")
            # Before the check, so an approval that cannot be posted fails the check. Once per commit: the review
            # event it fires runs the gate again.
            if not any((r.get("user") or {}).get("login") == app_login and r.get("state") == "APPROVED"
                       and r.get("commit_id") == args.head_sha for r in reviews):
                gh_api(["-X", "POST", f"repos/{args.repo}/pulls/{args.pr}/reviews", "--input", "-"], body=json.dumps({
                    "commit_id": args.head_sha, "event": "APPROVE",
                    "body": f"Claude approved this commit: {final} risk, no problem found in the diff. "
                            f"Reasons are in the `{policy['check_name']}` check.",
                }))
        payload = build_check_payload(policy, args.pr, args.head_sha, rating, approvers, passed, final, required, notes,
                                      merge_base=args.merge_base)
        gh_api(["-X", "POST", f"repos/{args.repo}/check-runs", "--input", "-"], body=json.dumps(payload))
        if args.verdict_posted:
            # Tells the workflow's failure step that a verdict stands on this SHA, so it must not post over it.
            # Listing check runs right after the POST is not reliable: the new run can be missing for a moment.
            with open(args.verdict_posted, "w", encoding="utf-8") as f:
                f.write(payload["conclusion"] + "\n")
    # Fail closed on any error, known or not: an uncaught one would skip the failure check below
    # and leave an earlier success standing on this SHA. Logged to stderr and posted, never silent.
    except Exception as e:  # noqa: BLE001
        cause = _cause(e)
        print(f"gate error: {cause}", file=sys.stderr)
        try:  # best effort: replace any earlier success on this SHA; no marker, so nothing is cached
            gh_api(["-X", "POST", f"repos/{args.repo}/check-runs", "--input", "-"], body=json.dumps({
                "name": check_name, "head_sha": args.head_sha,
                "status": "completed", "conclusion": "failure",
                "output": {"title": "gate error", "summary": "gate error: " + _code(cause)},
            }))
        except GH_ERRORS as post_error:
            print(f"gate error: failure check not posted: {_cause(post_error)}", file=sys.stderr)
        return 1
    print(f"{'PASS' if passed else 'FAIL'}: {payload['output']['title']}")
    return 0 if passed else 1


def _pattern(regex, what):
    def check(value):
        if not re.fullmatch(regex, value):
            raise argparse.ArgumentTypeError(f"invalid {what}: {value!r}")
        return value
    return check


def main(argv=None):
    # These values go into API paths, so validate their shape.
    repo = _pattern(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", "OWNER/REPO")
    sha = _pattern(r"[0-9a-f]{40}([0-9a-f]{24})?", "commit SHA")
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)

    cache = sub.add_parser("rating-cache").add_subparsers(dest="action", required=True).add_parser("get")
    cache.add_argument("--repo", required=True, type=repo)
    cache.add_argument("--sha", required=True, type=sha)
    cache.add_argument("--pr", required=True, type=int)
    cache.add_argument("--app-id", required=True, type=int)
    cache.add_argument("--merge-base", required=True, type=sha, help="merge base of the PR's base and head")
    cache.add_argument("--policy", default=DEFAULT_POLICY)
    cache.set_defaults(func=cmd_cache_get)

    merge_base = sub.add_parser("merge-base")
    merge_base.add_argument("--repo-dir", required=True, help="checkout with both commits; its files are not run")
    merge_base.add_argument("--base-sha", required=True, type=sha, help="tip of the default branch")
    merge_base.add_argument("--head-sha", required=True, type=sha)
    merge_base.set_defaults(func=cmd_merge_base)

    dependabot = sub.add_parser("is-dependabot")
    dependabot.add_argument("--repo", required=True, type=repo)
    dependabot.add_argument("--pr", required=True, type=int)
    dependabot.add_argument("--sha", required=True, type=sha)
    dependabot.add_argument("--base-sha", required=True, type=sha, help="the PR's base commit, on the default branch")
    dependabot.add_argument("--repo-dir", required=True, help="checkout with both commits; its files are not run")
    dependabot.set_defaults(func=cmd_dependabot)

    merged = sub.add_parser("is-merged")
    merged.add_argument("--repo", required=True, type=repo)
    merged.add_argument("--sha", required=True, type=sha)
    merged.add_argument("--base-ref", required=True)
    merged.set_defaults(func=cmd_is_merged)

    run = sub.add_parser("run")
    run.add_argument("--repo", required=True, type=repo)
    run.add_argument("--pr", required=True, type=int)
    run.add_argument("--head-sha", required=True, type=sha)
    run.add_argument("--app-id", required=True, type=int)
    run.add_argument("--base-ref", required=True)
    run.add_argument("--merge-base", required=True, type=sha, help="merge base the rating's diff was taken from")
    run.add_argument("--policy", required=True)
    run.add_argument("--rating", required=True)
    run.add_argument("--ai-approves", choices=("none", *RANKS), default="none",
                     help="highest risk tier where the AI's PASS is the approval; the App then posts an approving review")
    run.add_argument("--app-slug", default="", help="the App's slug, to recognise its own reviews")
    run.add_argument("--verdict-posted", help="file written once the verdict check is posted")
    run.set_defaults(func=cmd_run)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
