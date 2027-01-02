import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts"))
import gate

HEAD = "a" * 40
OLD = "b" * 40
BASE = "c" * 40  # merge base the rating was taken from
APP = 4242
POLICY = {"check_name": "pr-risk-gate", "approvals": {"low": 0, "medium": 1, "high": 2}}


def review(login, state, commit=HEAD, at="2026-01-01T00:00:00Z", type="User", assoc="MEMBER"):
    return {"user": {"login": login, "type": type}, "state": state, "commit_id": commit,
            "submitted_at": at, "author_association": assoc}


def pull(sha=HEAD, state="open", login="alice", number=7, base="main"):
    return {"number": number, "state": state, "head": {"sha": sha, "ref": "feature"}, "user": {"login": login},
            "base": {"ref": base, "repo": {"full_name": "o/r"}}}


def push(login="alice", after=HEAD, kind="push", type=None):
    type = type or ("Bot" if login.endswith("[bot]") else "User")
    return {"activity_type": kind, "ref": "refs/heads/feature", "after": after, "actor": {"login": login, "type": type}}


def rating(det="low", ai="low", verdict="PASS"):
    """verdict=None leaves the field out (a rating from before the verdict existed)."""
    r = {
        "deterministic": {"risk": det, "reasons": ["CI or workflow file"], "files": 1, "lines": 2},
        "ai": {"risk": ai, "verdict": verdict, "reason": "looks --> fine"},
    }
    if verdict is None:
        del r["ai"]["verdict"]
    return r


class ApproverTests(unittest.TestCase):
    def test_stale_approval_on_old_commit_does_not_count(self):
        self.assertEqual(gate.approvers_from_reviews([review("bob", "APPROVED", OLD)], HEAD, "alice"), set())

    def test_author_approval_does_not_count(self):
        reviews = [review("Alice", "APPROVED"), review("bob", "APPROVED")]
        self.assertEqual(gate.approvers_from_reviews(reviews, HEAD, "alice"), {"bob"})

    def test_latest_changes_requested_removes_earlier_approval(self):
        reviews = [
            review("bob", "CHANGES_REQUESTED", at="2026-01-02T00:00:00Z"),
            review("bob", "APPROVED", at="2026-01-01T00:00:00Z"),  # listed out of order on purpose
        ]
        self.assertEqual(gate.approvers_from_reviews(reviews, HEAD, "alice"), set())

    def test_reapproval_after_changes_requested_counts_once(self):
        reviews = [
            review("bob", "CHANGES_REQUESTED", at="2026-01-01T00:00:00Z"),
            review("BOB", "APPROVED", at="2026-01-02T00:00:00Z"),
        ]
        self.assertEqual(len(gate.approvers_from_reviews(reviews, HEAD, "alice")), 1)

    def test_dismissed_no_user_and_later_comment(self):
        reviews = [
            review("bob", "DISMISSED"),
            {"user": None, "state": "APPROVED", "commit_id": HEAD},
            review("carol", "APPROVED", at="2026-01-01T00:00:00Z"),
            review("carol", "COMMENTED", at="2026-01-02T00:00:00Z"),
        ]
        self.assertEqual(gate.approvers_from_reviews(reviews, HEAD, "alice"), set())

    def test_pending_ignored_and_list_order_breaks_ties(self):
        reviews = [
            review("bob", "APPROVED"),
            {**review("bob", "PENDING"), "submitted_at": None},
            review("carol", "APPROVED"),
            review("carol", "CHANGES_REQUESTED"),  # same timestamp: later in the list wins
        ]
        self.assertEqual(gate.approvers_from_reviews(reviews, HEAD, "alice"), {"bob"})

    def test_only_human_owner_member_collaborator_count(self):
        no_type = review("erin", "APPROVED")
        del no_type["user"]["type"]
        no_assoc = review("frank", "APPROVED")
        del no_assoc["author_association"]
        reviews = [
            review("o", "APPROVED", assoc="OWNER"), review("m", "APPROVED"),
            review("c", "APPROVED", assoc="COLLABORATOR"),
            review("app[bot]", "APPROVED", type="Bot"),
            review("dave", "APPROVED", assoc="CONTRIBUTOR"), review("eve", "APPROVED", assoc="NONE"),
            no_type, no_assoc,
        ]
        self.assertEqual(gate.approvers_from_reviews(reviews, HEAD, "alice"), {"o", "m", "c"})


class AccessTests(unittest.TestCase):
    def test_commit_logins(self):
        commit = {"author": {"login": "Bob"}, "committer": None}
        self.assertEqual(gate.commit_logins(commit), {"bob"})
        self.assertEqual(gate.commit_logins({"author": {"login": "a"}, "committer": {"login": "C"}}), {"a", "c"})
        self.assertEqual(gate.commit_logins({}), set())

    def test_with_write_access(self):
        perms = {"a": "admin", "m": "maintain", "w": "write", "t": "triage", "r": "read", "n": "none"}
        self.assertEqual(gate.with_write_access(set(perms) | {"missing"}, perms.__getitem__), {"a", "m", "w"})


class DecideTests(unittest.TestCase):
    def test_requirement_met_and_unmet_for_each_level(self):
        for risk, required in POLICY["approvals"].items():
            with self.subTest(risk=risk):
                self.assertEqual(gate.decide(rating(risk), required, POLICY), (True, risk, required))
                self.assertEqual(gate.decide(rating(risk), required - 1, POLICY), (False, risk, required))

    def test_max_rank_across_sources(self):
        self.assertEqual(gate.max_rank("low", "medium"), "medium")
        self.assertEqual(gate.max_rank("high", "low"), "high")
        self.assertEqual(gate.max_rank("low", "low"), "low")
        self.assertEqual(gate.decide(rating("low", "high"), 1, POLICY), (False, "high", 2))
        self.assertEqual(gate.decide(rating("medium", "low"), 2, POLICY), (True, "medium", 1))

    def test_low_risk_pass_needs_no_approval(self):
        self.assertEqual(gate.decide(rating("low"), 0, POLICY), (True, "low", 0))

    def test_changes_fails_even_with_enough_approvals(self):
        self.assertEqual(gate.decide(rating("low", verdict="CHANGES"), 2, POLICY), (False, "low", 0))
        self.assertEqual(gate.failures(rating("low", verdict="CHANGES"), 2, 0), ["AI review: CHANGES"])

    def test_major_always_needs_a_person(self):
        cases = (  # (final risk, ai_approves, extra, required)
            ("low", "none", 0, 1),  # a PASS needs nobody here
            ("medium", "none", 0, 1),
            ("high", "none", 0, 2),
            ("high", "medium", 0, 2),
            ("high", "high", 0, 1),  # Claude covers the tier, so only the major version is left to a person
            ("low", "high", 0, 1),
            ("high", "high", 1, 2),  # a bot pushed the head commit
            ("low", "none", 1, 2),
        )
        for risk, tier, extra, required in cases:
            with self.subTest(risk=risk, tier=tier, extra=extra):
                r = rating(risk, verdict="MAJOR")
                self.assertFalse(gate.ai_covers(r, risk, tier))
                self.assertEqual(gate.decide(r, required, POLICY, tier, extra), (True, risk, required))
                self.assertEqual(gate.decide(r, required - 1, POLICY, tier, extra), (False, risk, required))
        # What Claude cannot see keeps the full count.
        for reason in gate.NOT_FOR_AI:
            r = rating("high", verdict="MAJOR")
            r["deterministic"]["reasons"] = [reason + "x"]
            self.assertEqual(gate.decide(r, 1, POLICY, "high"), (False, "high", 2))

    def test_missing_or_unknown_verdict_fails_closed(self):
        for verdict in (None, "pass", "PASS ", "APPROVE", "", True, 1, ["PASS"], "major", "MAJOR ", ["MAJOR"]):
            with self.subTest(verdict=verdict):
                self.assertEqual(gate.decide(rating("low", verdict=verdict), 2, POLICY), (False, "low", 0))

    def test_failures_name_each_unmet_condition(self):
        self.assertEqual(gate.failures(rating("high"), 2, 2), [])
        self.assertEqual(gate.failures(rating("high"), 1, 2), ["approvals 1 of 2 required"])
        self.assertEqual(gate.failures(rating("high", verdict=None), 1, 2),
                         ["AI review: CHANGES", "approvals 1 of 2 required"])

    def test_unknown_risk_fails_closed(self):
        with self.assertRaises(ValueError):
            gate.decide(rating("low", "none"), 5, POLICY)


class SharedCommitTests(unittest.TestCase):
    def test_only_open_prs_with_this_head_count(self):
        others = [pull(sha=OLD, number=9)]
        self.assertIsNone(gate.shared_commit_failure([], HEAD, 7))
        self.assertIsNone(gate.shared_commit_failure([pull(), *others], HEAD, 7))
        self.assertEqual(gate.shared_commit_failure([pull(), pull(number=8), *others], HEAD, 7),
                         "commit is the head of 2 open PRs")


class PayloadTests(unittest.TestCase):
    def test_policy_id_covers_policy_and_rating_code(self):
        self.assertEqual(gate.policy_id(POLICY, "a"), gate.policy_id(dict(reversed(POLICY.items())), "a"))
        self.assertNotEqual(gate.policy_id(POLICY, "a"), gate.policy_id(POLICY, "b"))  # risk.py or prompt changed
        self.assertNotEqual(gate.policy_id(POLICY, "a"), gate.policy_id({**POLICY, "deleted_test_risk": "medium"}, "a"))
        self.assertEqual(gate.policy_id(POLICY), gate.policy_id(POLICY, gate.rater_digest()))
        with mock.patch.object(gate, "RATER_FILES", ("missing.py",)), self.assertRaises(OSError):
            gate.rater_digest()

    def test_rater_digest_changes_with_each_rating_file(self):
        # ai_rate.sh holds the model flags, the JSON schema and the validation, so it must be one of them.
        self.assertEqual({os.path.basename(f) for f in gate.RATER_FILES}, {"risk.py", "ai_rate.sh", "hashes.py", "gate.py", "pr-gate.yml", "package-lock.json",
                                                                          "risk.md", "dependabot.md", "hashes.md"})
        with tempfile.TemporaryDirectory() as tmp:
            here = os.path.join(tmp, "scripts")
            os.mkdir(here)
            for f in gate.RATER_FILES:
                os.makedirs(os.path.dirname(os.path.join(here, f)), exist_ok=True)
                with open(os.path.join(gate.HERE, f), "rb") as src, open(os.path.join(here, f), "wb") as dst:
                    dst.write(src.read())
            with mock.patch.object(gate, "HERE", here):
                for f in gate.RATER_FILES:
                    before = gate.rater_digest()
                    with open(os.path.join(here, f), "ab") as fh:
                        fh.write(b"\n")
                    self.assertNotEqual(before, gate.rater_digest(), f)

    def test_payload_and_marker_round_trip(self):
        r = rating("high", "medium")
        p = gate.build_check_payload(POLICY, 7, HEAD, r, {"bob"}, False, "high", 2, merge_base=BASE)
        self.assertEqual((p["name"], p["head_sha"], p["status"], p["conclusion"]),
                         ("pr-risk-gate", HEAD, "completed", "failure"))
        for part in ("high", "1 of 2", "CI or workflow file", "looks --> fine", "bob", "**AI review:** PASS",
                     "**Failed:** approvals 1 of 2 required"):
            self.assertIn(part, p["output"]["summary"])
        for verdict in ("CHANGES", None, "<b>PASS"):  # the summary never shows a raw verdict value
            s = gate.build_check_payload(POLICY, 7, HEAD, rating("high", verdict=verdict), {"bob"}, False, "high", 2, merge_base=BASE)
            self.assertIn("**AI review:** CHANGES", s["output"]["summary"])
            self.assertIn("**Failed:** AI review: CHANGES; approvals 1 of 2 required", s["output"]["summary"])
            self.assertNotIn("<b>", s["output"]["summary"])
        ok = gate.build_check_payload(POLICY, 7, HEAD, r, {"b", "c"}, True, "high", 2, merge_base=BASE)["output"]["summary"]
        self.assertNotIn("**Failed:**", ok)
        self.assertEqual(p["output"]["text"].count("-->"), 1)  # rating text cannot close the comment
        self.assertEqual(gate.parse_marker(p["output"]["text"]), {**r, "pr": 7, "policy": gate.policy_id(POLICY), "base": BASE})
        self.assertEqual(gate.build_check_payload(POLICY, 7, HEAD, r, {"b", "c"}, True, "high", 2, merge_base=BASE)["conclusion"], "success")

    def test_a_rating_of_any_size_is_cached(self):
        unseen = "hidden Unicode control character in z.py:1"
        for reasons in (["Infrastructure as code: " + "\u202e" * 70000], ["<\U0001f468" * 40000 + str(i) for i in range(3000)] + [unseen]):
            r = rating("medium", "low", "CHANGES")
            r["deterministic"]["reasons"] = reasons
            p = gate.build_check_payload(POLICY, 7, "a" * 40, r, [], False, "medium", 1, merge_base=BASE)
            self.assertLessEqual(len(p["output"]["text"]), gate.TEXT_LIMIT)
            marker = gate.parse_marker(p["output"]["text"])
            self.assertEqual((marker["ai"]["verdict"], marker["pr"]), ("CHANGES", 7))
            self.assertEqual(unseen in marker["deterministic"]["reasons"], unseen in reasons)

    def test_ai_reason_is_redacted_in_summary_and_marker(self):
        with open(os.path.join(gate.HERE, "..", "policy", "policy.json")) as fh:
            policy = {**POLICY, "secret_patterns": json.load(fh)["secret_patterns"]}
        key, token, opaque = "AKIA" + "ABCDEFGHIJ234567", 'token = "' + "s3cr3tvalue" * 2 + '"', "Zx9" * 13 + "q"
        r = rating("high")
        r["ai"]["reason"] = f"quotes {key} and {token} and {opaque} here"
        p = gate.build_check_payload(policy, 7, HEAD, r, set(), False, "high", 2, merge_base=BASE)
        for part in (key, "s3cr3tvalue", opaque):
            self.assertNotIn(part, p["output"]["summary"])
            self.assertNotIn(part, p["output"]["text"])
        self.assertIn("AI: quotes [redacted] and [redacted] and [redacted] here", p["output"]["summary"])
        self.assertEqual(gate.parse_marker(p["output"]["text"])["ai"]["reason"], "quotes [redacted] and [redacted] and [redacted] here")
        self.assertIn(key, r["ai"]["reason"])  # the caller's rating is not changed
        # A pattern that stops early takes the rest of the token with it.
        for token in ("xoxb-" + "1" * 12 + "-SecretPartOfTheToken1234", "sk-ant-" + "a" * 20 + "SecretTail0123456789",
                      "glpat-" + "a" * 20 + ".SecretTail", "ghs_" + "12_eyJ" + "a" * 20 + ".SecretTail0123.b"):
            self.assertEqual(gate.redact(f"has {token} here", policy), "has [redacted] here")
        self.assertEqual(gate.redact("touches a.py, b.py; low risk", policy), "touches a.py, b.py; low risk")

    def test_a_missing_ai_answer_is_not_cached(self):
        for reason, cached in (("AI rating unavailable: CLI exit 1", False), ("AI rating disabled (no key)", False),
                               ("diff too large to rate", True), ("adds a helper", True)):
            r = rating("high", "high", "CHANGES")
            r["ai"]["reason"] = reason
            p = gate.build_check_payload(POLICY, 7, HEAD, r, set(), False, "high", 2, merge_base=BASE)
            self.assertEqual(gate.parse_marker(p["output"]["text"]) is not None, cached, reason)
            self.assertIn(reason, p["output"]["summary"])
        with open(os.path.join(gate.HERE, "ai_rate.sh"), encoding="utf-8") as f:
            script = f.read()
        for prefix in gate.AI_NO_ANSWER:
            self.assertIn(f'fallback "{prefix}', script)

    def test_parse_marker_rejects_bad_input(self):
        for text in (None, "", "no marker", "<!-- pr-risk-gate-rating: {oops -->",
                     '<!-- pr-risk-gate-rating: {"deterministic":{"risk":"low"},"ai":{"risk":"bogus","verdict":"PASS"}} -->',
                     # No verdict string (a rating cached before the verdict existed): not reusable.
                     '<!-- pr-risk-gate-rating: {"deterministic":{"risk":"low"},"ai":{"risk":"low"}} -->',
                     '<!-- pr-risk-gate-rating: {"deterministic":{"risk":"low"},"ai":{"risk":"low","verdict":null}} -->'):
            self.assertIsNone(gate.parse_marker(text))


def bot_commit(sha=HEAD, author="dependabot[bot]", committer="web-flow", verified=True):
    return {"sha": sha, "author": {"login": author}, "committer": {"login": committer},
            "commit": {"verification": {"verified": verified}}}


BOT_PR = {**pull(), "user": {"login": "dependabot[bot]", "type": "Bot"}}


class DependabotTests(unittest.TestCase):
    def test_only_dependabots_own_verified_commits(self):
        bot = "dependabot[bot]"
        self.assertTrue(gate.is_dependabot(BOT_PR, [bot_commit(OLD), bot_commit()], [push(bot), push(bot, OLD)], HEAD))
        # A push that a later force push removed from the PR does not matter.
        self.assertTrue(gate.is_dependabot(BOT_PR, [bot_commit()], [push(bot), push("alice", BASE)], HEAD))
        # Commits that all look like Dependabot's, as after a squash merge of an edited Dependabot PR into this branch.
        pushes = {"by a person": [push("mallory"), push(bot, OLD)], "below the head, by a person": [push(bot), push("mallory", OLD)],
                  "of the head unknown": [push(bot, OLD)], "below the head, unknown": [push(bot)], "without an actor": [{"after": HEAD}], "none": []}
        for name, activity in pushes.items():
            with self.subTest(push=name):
                self.assertFalse(gate.is_dependabot(BOT_PR, [bot_commit(OLD), bot_commit()], activity, HEAD))
        cases = {
            "opened by a person": (pull(), [bot_commit()]),
            "a person named like the bot": ({**BOT_PR, "user": {"login": "dependabot[bot]", "type": "User"}}, [bot_commit()]),
            "a person pushed on top": (BOT_PR, [bot_commit(OLD), bot_commit(author="alice")]),
            "a person pushed below": (BOT_PR, [bot_commit(OLD, author="alice"), bot_commit()]),
            "claimed author, unsigned": (BOT_PR, [bot_commit(verified=False)]),
            "claimed author, signed by a person": (BOT_PR, [bot_commit(committer="alice")]),
            "truthy, not true": (BOT_PR, [bot_commit(verified="yes")]),
            "no verification": (BOT_PR, [{**bot_commit(), "commit": {}}]),
            "no author": (BOT_PR, [{**bot_commit(), "author": None}]),
            "no commits": (BOT_PR, []),
            "list stops before the head": (BOT_PR, [bot_commit(OLD)]),
            "head moved": ({**BOT_PR, "head": {"sha": OLD}}, [bot_commit()]),
        }
        for name, (pr, commits) in cases.items():
            with self.subTest(name):
                self.assertFalse(gate.is_dependabot(pr, commits, [push(bot), push(bot, OLD)], HEAD))

    def test_update_branch_merges_are_skipped_only_when_proven(self):
        bot, mid = "dependabot[bot]", "d" * 40

        def merge(sha, ours, author="alice"):
            return {**bot_commit(sha, author=author), "parents": [{"sha": ours}, {"sha": BASE}]}

        def check(commits, activity, proven=(HEAD, mid)):
            return gate.is_dependabot(BOT_PR, commits, activity, HEAD, lambda c: c["sha"] in proven)

        one, two = [bot_commit(OLD), merge(HEAD, OLD)], [bot_commit(OLD), merge(mid, OLD), merge(HEAD, mid)]
        self.assertTrue(check(one, [push("alice"), push(bot, OLD)]))
        self.assertTrue(check(two, [push("alice"), push("bob", mid), push(bot, OLD)]))
        cases = {
            # Dependabot has since replaced this commit; a person brought it back under a merge.
            "commit below is not Dependabot's newest push": check(one, [push("alice"), push(bot, BASE), push(bot, OLD)]),
            "not proven": check(one, [push("alice"), push(bot, OLD)], proven=()),
            "one of two not proven": check(two, [push("alice"), push(bot, OLD)], proven=(HEAD,)),
            # Looks like Dependabot's commit, but arrived together with the merge: nobody saw Dependabot push it.
            "commit below never pushed by Dependabot": check(one, [push("alice")]),
            "commit below pushed by a person": check(one, [push("alice"), push("alice", OLD)]),
            "a person's commit below": check([bot_commit(OLD, author="alice"), merge(HEAD, OLD)], [push("alice"), push(bot, OLD)]),
            "first parent is not in the PR": check([bot_commit(OLD), merge(HEAD, BASE)], [push("alice"), push(bot, OLD)]),
            "three parents": check([bot_commit(OLD), {**merge(HEAD, OLD), "parents": [{"sha": OLD}] * 3}],
                                   [push("alice"), push(bot, OLD)]),
        }
        for name, result in cases.items():
            with self.subTest(name):
                self.assertFalse(result)

    def test_merge_adds_nothing_on_real_commits(self):
        with tempfile.TemporaryDirectory() as repo:
            def git(*args):
                return subprocess.run(["git", "-C", repo, "-c", "user.name=t", "-c", "user.email=t@example.com",
                                       "-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null", *args],
                                      check=True, capture_output=True, text=True).stdout.strip()

            def commit(**files):
                for name, text in files.items():
                    with open(os.path.join(repo, name), "w", encoding="utf-8", newline="\n") as f:
                        f.write(text)
                git("add", "-A")
                git("commit", "-q", "--allow-empty", "-m", "c")
                return git("rev-parse", "HEAD")

            def merged(theirs, **edit):
                git("checkout", "-q", "--detach", bump)
                git("merge", "-q", "--no-commit", "--no-ff", "-s", "ours" if theirs == clash else "ort", theirs)
                sha = commit(**edit)
                return {"sha": sha, "parents": [{"sha": bump}, {"sha": theirs}]}

            git("init", "-q", "-b", "main")
            commit(pins="a==1\n", app="x\n")
            git("checkout", "-q", "-b", "bump")
            bump = commit(pins="a==2\n")
            git("checkout", "-q", "main")
            new_main = commit(app="y\n")
            clash = commit(pins="a==3\n")
            git("checkout", "-q", "-b", "side", new_main)
            side = commit(other="z\n")

            self.assertTrue(gate.merge_adds_nothing(repo, merged(new_main), clash))
            cases = {
                "edited in the merge": (merged(new_main, app="evil\n"), clash),
                "file added in the merge": (merged(new_main, extra="evil\n"), clash),
                "conflict settled by hand": (merged(clash), clash),
                "other parent not on the default branch": (merged(side), clash),
                "other parent newer than the base": (merged(new_main), bump),
                "unknown commit": ({"sha": HEAD, "parents": [{"sha": bump}, {"sha": new_main}]}, clash),
            }
            for name, (c, base) in cases.items():
                with self.subTest(name):
                    self.assertFalse(gate.merge_adds_nothing(repo, c, base))


class CliTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.policy = self.write("policy.json", POLICY)

    def write(self, name, data):
        path = os.path.join(self.dir.name, name)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f)
        return path

    def run_main(self, argv, outputs):
        calls = []

        def fake_run(cmd, **kwargs):
            calls.append((cmd, kwargs.get("input")))
            return SimpleNamespace(stdout=outputs(cmd) if callable(outputs) else outputs.pop(0))

        out = io.StringIO()
        with mock.patch.object(gate.subprocess, "run", fake_run), contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(io.StringIO()):
            code = gate.main(argv)
        return code, out.getvalue(), calls

    def run_argv(self, policy=None, rating_path=None):
        return ["run", "--repo", "o/r", "--pr", "7", "--head-sha", HEAD, "--app-id", str(APP), "--base-ref", "main",
                "--merge-base", BASE, "--policy", policy or self.policy,
                "--rating", rating_path or self.write("rating.json", rating("low", "high"))]

    def run_gate(self, reviews_out, pr=None, head_prs=None, commit=None, perms=None, rating_data=None, activity=None,
                 extra=(), post_fails=False):
        """-> (exit code, stdout, gh calls).
        Calls: PR, open PRs, reviews, head commit, one permission per candidate, check POST.
        perms maps login -> permission (default write); the value "error" makes that lookup fail."""
        def route(cmd):
            path = cmd[-1]
            if "POST" in cmd:
                if post_fails:
                    raise subprocess.CalledProcessError(1, cmd, stderr="HTTP 502")
                return "{}"
            if "/collaborators/" in path:
                permission = (perms or {}).get(path.split("/")[-2], "write")
                if permission == "error":
                    raise subprocess.CalledProcessError(1, cmd, stderr="HTTP 404")
                return json.dumps({"permission": permission})
            if "/reviews" in path:
                return reviews_out
            if "/activity?" in path:
                if activity == "error":
                    raise subprocess.CalledProcessError(1, cmd, stderr="HTTP 403")
                return activity if isinstance(activity, str) else json.dumps([push()] if activity is None else activity)
            if path.endswith(f"commits/{HEAD}"):
                return json.dumps(commit or {"author": {"login": "alice"}, "committer": {"login": "web-flow"}})
            if "/pulls?state=open&" in path:
                return json.dumps(head_prs or [pull()])
            return json.dumps(pr or pull())
        rating_path = self.write("rating.json", rating_data) if rating_data else None
        return self.run_main(self.run_argv(rating_path=rating_path) + list(extra), route)

    def test_run_verdict_and_approvals_per_tier(self):
        reviews = [review("bob", "APPROVED"), review("carol", "APPROVED")]
        cases = (  # (risk, verdict, approvals, exit code, text expected in the summary)
            ("low", "PASS", 0, 0, "**AI review:** PASS"),
            ("low", "CHANGES", 2, 1, "**Failed:** AI review: CHANGES"),
            ("low", None, 2, 1, "**Failed:** AI review: CHANGES"),
            ("low", "APPROVED", 2, 1, "**Failed:** AI review: CHANGES"),
            ("medium", "PASS", 0, 1, "**Failed:** approvals 0 of 1 required"),
            ("medium", "PASS", 1, 0, "1 of 1"),
            ("medium", "CHANGES", 1, 1, "**Failed:** AI review: CHANGES"),
            ("high", "PASS", 1, 1, "**Failed:** approvals 1 of 2 required"),
            ("high", "PASS", 2, 0, "2 of 2"),
            ("high", "CHANGES", 1, 1, "**Failed:** AI review: CHANGES; approvals 1 of 2 required"),
        )
        for risk, verdict, n, want, text in cases:
            with self.subTest(risk=risk, verdict=verdict, approvals=n):
                r = rating(risk, verdict=verdict)
                code, _, calls = self.run_gate(json.dumps(reviews[:n]), rating_data=r)
                body = json.loads(calls[-1][1])
                self.assertEqual((code, body["conclusion"]), (want, "failure" if want else "success"))
                self.assertIn(text, body["output"]["summary"])
                # The marker keeps the rating as given; one without a verdict is not reusable from the cache.
                self.assertEqual(gate.parse_marker(body["output"]["text"]), None if verdict is None else {**r, "pr": 7, "policy": gate.policy_id(POLICY), "base": BASE})

    def test_ai_approves_up_to_the_tier_and_posts_one_review(self):
        app = review("gate-app[bot]", "APPROVED", type="Bot", assoc="NONE")
        secret = rating("high")
        secret["deterministic"]["reasons"] = ["possible secret in a.py:3"]
        undone = rating("high")
        undone["deterministic"]["reasons"] = ["changed and undone inside the PR: .github/workflows/x.yml"]
        hidden = rating("high")
        hidden["deterministic"]["reasons"] = ["hidden Unicode control character in a.py:3"]
        outside, renamed = rating("high"), rating("medium")
        outside["deterministic"]["reasons"] = ["symlink that leaves the repository: scripts"]
        renamed["deterministic"]["reasons"] = ["text or binary file under a name of another type: run.py"]
        submodule = rating("high")
        submodule["deterministic"]["reasons"] = ["submodule pointer changed: vendor/lib"]
        cases = (  # (ai_approves, rating, reviews, exit code, the App posts an approval)
            ("none", rating("medium"), [], 1, False),
            ("high", submodule, [], 1, False),
            ("high", undone, [], 1, False),
            ("high", hidden, [], 1, False),
            ("high", outside, [], 1, False),
            ("high", renamed, [], 1, False),
            ("none", rating("low"), [], 0, False),
            ("medium", rating("low"), [], 0, True),
            ("medium", rating("medium"), [], 0, True),
            ("medium", rating("high"), [], 1, False),
            ("medium", rating("low", "high"), [], 1, False),
            ("high", rating("high"), [], 0, True),
            ("high", rating("high", verdict="CHANGES"), [], 1, False),
            ("high", rating("high", verdict=None), [], 1, False),
            ("high", secret, [], 1, False),
            # Its own review fires the gate again: no second one. An approval of an older commit does not count.
            ("high", rating("high"), [app], 0, False),
            ("high", rating("high"), [{**app, "commit_id": OLD}], 0, True),
            # A human who dismissed Claude's approval, or who wants changes, wins.
            ("high", rating("high"), [{**app, "state": "DISMISSED"}], 1, False),
            ("high", rating("high"), [{**app, "state": "DISMISSED", "commit_id": OLD}], 0, True),
            ("high", rating("high"), [review("bob", "CHANGES_REQUESTED", OLD),
                                      review("bob", "COMMENTED", at="2026-01-02T00:00:00Z")], 1, False),
            ("high", rating("high"), [review("bob", "CHANGES_REQUESTED"),
                                      review("bob", "APPROVED", at="2026-01-02T00:00:00Z")], 0, True),
            # The author can dismiss a request for changes, so a dismissed review holds until that person approves.
            ("high", rating("high"), [review("bob", "DISMISSED", OLD)], 1, False),
            # The latest review by time decides, whatever the list order or the login's case.
            ("high", rating("high"), [review("BOB", "CHANGES_REQUESTED", at="2026-01-02T00:00:00Z"),
                                      review("bob", "APPROVED")], 1, False),
            # Write access decides whose request counts, not the association: eve has read, zed's lookup fails.
            ("high", rating("high"), [review("bob", "CHANGES_REQUESTED", assoc="NONE")], 1, False),
            ("high", rating("high"), [review("eve", "CHANGES_REQUESTED", assoc="NONE")], 0, True),
            ("high", rating("high"), [review("zed", "CHANGES_REQUESTED")], 1, False),
            ("high", rating("high"), [review("lint[bot]", "CHANGES_REQUESTED", type="Bot")], 0, True),
        )
        for tier, r, reviews, want, approves in cases:
            with self.subTest(tier=tier, rating=r, reviews=reviews):
                code, _, calls = self.run_gate(json.dumps(reviews), rating_data=r, perms={"eve": "read", "zed": "error"},
                                               extra=["--ai-approves", tier, "--app-slug", "gate-app"])
                self.assertEqual((code, json.loads(calls[-1][1])["conclusion"]), (want, "failure" if want else "success"))
                posted = [json.loads(b) for c, b in calls if "repos/o/r/pulls/7/reviews" in c and "POST" in c]
                self.assertEqual([(p["event"], p["commit_id"]) for p in posted], [("APPROVE", HEAD)] if approves else [])

    def test_a_major_bump_waits_for_one_person(self):
        extra = ["--ai-approves", "high", "--app-slug", "gate-app"]
        bob, app = review("bob", "APPROVED"), review("gate-app[bot]", "APPROVED", type="Bot", assoc="NONE")
        cases = (  # (reviews, approvals text, exit code)
            ([], "0 of 1", 1),
            ([bob], "1 of 1", 0),
            ([app], "0 of 1", 1),  # Claude's own earlier approval is not a person's
            ([review("alice", "APPROVED")], "0 of 1", 1),  # the author
            ([{**bob, "commit_id": OLD}], "0 of 1", 1),
            ([review("eve", "APPROVED")], "0 of 1", 1),  # read access only
            ([bob, review("carol", "CHANGES_REQUESTED")], "1 of 2", 1),
        )
        for reviews, text, want in cases:
            with self.subTest(reviews=reviews):
                code, _, calls = self.run_gate(json.dumps(reviews), rating_data=rating("high", verdict="MAJOR"),
                                               perms={"eve": "read"}, extra=extra)
                body = json.loads(calls[-1][1])
                self.assertEqual((code, body["conclusion"]), (want, "failure" if want else "success"))
                self.assertIn(f"**Approvals:** {text} required", body["output"]["summary"])
                self.assertIn("**AI review:** MAJOR", body["output"]["summary"])
                self.assertIn("read the release notes", body["output"]["summary"])
                # Claude never approves it, before or after the person does.
                self.assertFalse([c for c, _ in calls if "repos/o/r/pulls/7/reviews" in c and "POST" in c])
                # The person's review re-runs the gate, which must find the same rating in the cache.
                self.assertEqual(gate.parse_marker(body["output"]["text"])["ai"]["verdict"], "MAJOR")

    def test_ai_approval_fails_closed(self):
        extra = ["--ai-approves", "high", "--app-slug", "gate-app"]
        # The review is posted before the check, so one that cannot be posted never follows a success.
        code, _, calls = self.run_gate("[]", rating_data=rating("high"), extra=extra, post_fails=True)
        posts = [(c, json.loads(b)) for c, b in calls if "POST" in c]
        self.assertEqual((code, [b.get("event") or b["conclusion"] for _, b in posts]), (1, ["APPROVE", "failure"]))
        # No slug: the App could not recognise its own review and would post one on every run.
        code, _, calls = self.run_gate("[]", rating_data=rating("low"), extra=extra[:2])
        self.assertEqual((code, json.loads(calls[-1][1])["conclusion"]), (1, "failure"))
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            gate.main(self.run_argv() + ["--ai-approves", "all"])
        # ai_covers recognises a secret by the text risk.py writes.
        with open(os.path.join(gate.HERE, "risk.py"), encoding="utf-8") as f:
            source = f.read()
        for reason in gate.NOT_FOR_AI:
            self.assertIn(reason + "{", source)

    def test_run_passes_across_pages_and_posts_check(self):
        pages = json.dumps([review("bob", "APPROVED")]) + json.dumps([review("carol", "APPROVED")])
        code, _, calls = self.run_gate(pages)
        self.assertEqual(code, 0)
        self.assertEqual(calls[0][0][2:], ["repos/o/r/pulls/7"])  # the PR is fetched before anything else
        # Every open PR, not commits/SHA/pulls: GitHub leaves open fork PRs out of that list.
        self.assertEqual(calls[1][0][2:], ["--paginate", "repos/o/r/pulls?state=open&per_page=100"])
        self.assertEqual([c[0][-1] for c in calls[3:7]], [
            f"repos/o/r/commits/{HEAD}", "repos/o/r/activity?ref=refs%2Fheads%2Ffeature&per_page=100"] + [
            f"repos/o/r/collaborators/{u}/permission" for u in ("bob", "carol")])
        cmd, body = calls[-1]
        self.assertEqual(cmd[:4], ["gh", "api", "-X", "POST"])
        self.assertEqual(cmd[-2:], ["--input", "-"])
        self.assertEqual(json.loads(body)["conclusion"], "success")

    def test_run_fails_when_unmet_and_on_bad_api_output(self):
        code, _, calls = self.run_gate(json.dumps([review("bob", "APPROVED")]))
        self.assertEqual(code, 1)
        self.assertEqual(json.loads(calls[-1][1])["conclusion"], "failure")
        code, _, calls = self.run_gate("not json")
        self.assertEqual((code, len(calls)), (1, 4))
        self.assertEqual(json.loads(calls[-1][1])["conclusion"], "failure")  # error overwrites any earlier success

    def test_run_excludes_head_commit_author_and_committer(self):
        both = json.dumps([review("bob", "APPROVED"), review("carol", "APPROVED")])
        self.assertEqual(self.run_gate(both)[0], 0)
        for commit in ({"author": {"login": "Bob"}, "committer": None},
                       {"author": None, "committer": {"login": "BOB"}}):
            with self.subTest(commit=commit):
                code, _, calls = self.run_gate(both, commit=commit)
                self.assertEqual(code, 1)
                self.assertIn("1 of 2", json.loads(calls[-1][1])["output"]["summary"])
                self.assertFalse(any("collaborators/bob/" in c[0][-1] for c in calls))

    def test_run_excludes_the_pusher_of_the_head_commit(self):
        both = json.dumps([review("bob", "APPROVED"), review("carol", "APPROVED")])
        # bob pushed the head commit (author and committer say alice): his approval does not count.
        for activity in ([push("Bob")], [push("bob", kind="force_push"), push("carol", after=OLD)],
                         [push("bob", kind="branch_creation")], [push("dave"), push("bob")]):
            with self.subTest(activity=activity):
                code, _, calls = self.run_gate(both, activity=activity)
                self.assertEqual(code, 1)
                self.assertIn("1 of 2", json.loads(calls[-1][1])["output"]["summary"])
                self.assertFalse(any("collaborators/bob/" in c[0][-1] for c in calls))
        # An older push by carol does not matter; only the push that set the head commit does.
        self.assertEqual(self.run_gate(both, activity=[push("dave"), push("carol", after=OLD)])[0], 0)

    def test_run_bot_push_needs_one_more_approval(self):
        # A writer can push through a workflow token and then approve: the log names the bot, not the writer.
        one, two = json.dumps([review("bob", "APPROVED")]), json.dumps([review("bob", "APPROVED"), review("carol", "APPROVED")])
        medium = rating("medium", "low")
        self.assertEqual(self.run_gate(one, rating_data=medium)[0], 0)
        for activity in ([push("github-actions[bot]")], [push("renovate[bot]"), push("dave")],
                         [{"after": HEAD, "actor": {"login": "x"}}]):  # no type: treated as a bot
            with self.subTest(activity=activity):
                code, _, calls = self.run_gate(one, rating_data=medium, activity=activity)
                body = json.loads(calls[-1][1])
                self.assertEqual((code, body["output"]["title"]), (1, "medium risk: 1/2 approvals"))
                self.assertIn("a bot pushed the head commit", body["output"]["summary"])
                self.assertEqual(self.run_gate(two, rating_data=medium, activity=activity)[0], 0)
                self.assertEqual(self.run_gate(two, activity=activity)[0], 1)  # high: 2 of 3
        bot = [push("github-actions[bot]")]
        self.assertEqual(self.run_gate(one, rating_data=rating("low", "low"), activity=bot)[0], 0)  # low still needs none
        self.assertEqual(self.run_gate(one, rating_data=medium, activity=[push("dependabot[bot]")])[0], 0)

    def test_run_unknown_pusher_counts_no_approval(self):
        both = json.dumps([review("bob", "APPROVED"), review("carol", "APPROVED")])
        no_actor = [{"activity_type": "push", "after": HEAD, "actor": None}]
        for activity in ([], [push(after=OLD)], no_actor, "error", "not json", json.dumps({"message": "x"})):
            with self.subTest(activity=activity):
                code, _, calls = self.run_gate(both, activity=activity)
                body = json.loads(calls[-1][1])
                self.assertEqual((code, body["conclusion"]), (1, "failure"))
                self.assertIn("0 of 2", body["output"]["summary"])
                self.assertIn("pusher of the head commit is unknown", body["output"]["summary"])
                self.assertIn("text", body["output"])  # a normal verdict with its marker, not a gate error
        # Low risk needs no human, so an unknown pusher does not block it.
        code, _, _ = self.run_gate(both, activity="error", rating_data=rating("low", "low"))
        self.assertEqual(code, 0)
        # No head ref on the PR: unknown pusher too.
        pr = pull()
        del pr["head"]["ref"]
        self.assertEqual(self.run_gate(both, pr=pr)[0], 1)

    def test_head_pushers(self):
        self.assertEqual(gate.head_pushers([push("Bob"), push("carol", after=OLD)], HEAD), {"bob"})
        self.assertIsNone(gate.head_pushers([push("carol", after=OLD)], HEAD))
        self.assertIsNone(gate.head_pushers([push("bob"), {"after": HEAD}], HEAD))

    def test_run_counts_only_write_access(self):
        both = json.dumps([review("bob", "APPROVED"), review("carol", "APPROVED")])
        for permission in ("read", "triage", "none", "error"):
            with self.subTest(permission=permission):
                code, _, calls = self.run_gate(both, perms={"carol": permission})
                body = json.loads(calls[-1][1])
                # A failed lookup drops carol only: the normal verdict is posted, with its marker.
                self.assertEqual((code, body["conclusion"]), (1, "failure"))
                self.assertIn("1 of 2", body["output"]["summary"])
                self.assertIn("text", body["output"])
        for permission in ("write", "maintain", "admin"):
            self.assertEqual(self.run_gate(both, perms={"carol": permission})[0], 0)

    def test_run_takes_author_from_pr(self):
        both = json.dumps([review("alice", "APPROVED"), review("bob", "APPROVED")])
        # alice wrote the PR: her approval does not count, so high risk (2 required) fails.
        self.assertEqual(self.run_gate(both)[0], 1)
        self.assertEqual(self.run_gate(both, pr=pull(login="carol"), commit={"author": {"login": "carol"}},
                                       activity=[push("carol")])[0], 0)
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            gate.main(self.run_argv() + ["--author", "carol"])  # the flag is gone

    def test_run_fails_closed_before_reviews(self):
        two = [pull(), pull(number=8)]
        cases = (("PR targets release, not the default branch", {"pr": pull(base="release")}),
                 ("PR moved or closed", {"pr": pull(sha=OLD)}),
                 ("PR moved or closed", {"pr": pull(state="closed")}),
                 ("commit is the head of 2 open PRs", {"head_prs": two}),
                 ("commit is the head of 2 open PRs", {"head_prs": two[1:]}))  # this one merged between the two lookups
        for reason, kwargs in cases:
            with self.subTest(kwargs=kwargs):
                code, _, calls = self.run_gate("[]", **kwargs)
                self.assertEqual(code, 1)
                cmd, body = calls[-1]  # the failing check; reviews were never fetched
                self.assertEqual(cmd[2:5], ["-X", "POST", "repos/o/r/check-runs"])
                self.assertFalse(any("/reviews" in c[0][-1] for c in calls))
                body = json.loads(body)
                self.assertEqual((body["head_sha"], body["conclusion"]), (HEAD, "failure"))
                self.assertIn(reason, body["output"]["summary"])
                self.assertNotIn("text", body["output"])

    def test_run_posts_nothing_on_a_merged_pr(self):
        # Merged during the run Claude's own approval started: a failing check there would be false.
        at = {"merged_at": "2026-12-25T00:50:07Z"}
        merged, other = {**pull(state="closed"), **at}, pull(number=9, sha=OLD)
        code, _, calls = self.run_gate("[]", pr=merged, head_prs=[other])
        self.assertEqual((code, len(calls)), (0, 2))
        # Another commit was merged, or into another branch, or not at all, or the commit also heads an open PR.
        for pr, still_open in (({**pull(state="closed", base="attacker"), **at}, other), ({**pull(sha=OLD, state="closed"), **at}, other),
                               ({**pull(state="closed"), "merged_at": None}, other), (merged, pull(number=8))):
            with self.subTest(pr=pr, still_open=still_open):
                code, _, calls = self.run_gate("[]", pr=pr, head_prs=[still_open])
                self.assertEqual((code, json.loads(calls[-1][1])["conclusion"]), (1, "failure"))

    def test_is_merged(self):
        # For a run that starts just after the merge: GitHub attaches no PR to it.
        argv = ["is-merged", "--repo", "o/r", "--sha", HEAD, "--base-ref", "main"]
        merged = {**pull(state="closed"), "merged_at": "2026-12-25T00:50:07Z"}
        other = json.dumps([pull(number=9, sha=OLD)])
        for name, prs, still_open, want in (
            ("merged", [merged], other, "true\n"),
            ("no PR", [], other, "false\n"),
            ("closed unmerged", [{**merged, "merged_at": None}], other, "false\n"),
            ("merged elsewhere", [{**merged, "base": {**merged["base"], "ref": "attacker"}}], other, "false\n"),
            # A fork's lookup also lists the PRs of the repo it was forked from.
            ("merged in another repo", [{**merged, "base": {"ref": "main", "repo": {"full_name": "up/r"}}}], other, "false\n"),
            # The first lookup leaves out fork PRs, so only the list of open PRs shows this one. It is on page two.
            ("the commit also heads an open PR", [merged], other + json.dumps([pull(number=8)]), "false\n"),
        ):
            with self.subTest(name):
                code, out, calls = self.run_main(argv, [json.dumps(prs), still_open])
                self.assertEqual((code, out), (0, want))
                self.assertEqual([c[0][2:] for c in calls], [["--paginate", f"repos/o/r/commits/{HEAD}/pulls?per_page=100"],
                                                             ["--paginate", "repos/o/r/pulls?state=open&per_page=100"]])
        # A lookup that fails stops the step, so the job posts its failing check.
        for outputs in ([json.dumps([merged]), "not json"], ["not json", other], *([json.dumps([merged]), odd] for odd in ('{"message":"x"}', "", "{}", "[]{}", "[{}]", '[{"head":null}]'))):
            with self.subTest(outputs=outputs), self.assertRaises((ValueError, LookupError, TypeError)):
                self.run_main(argv, outputs)

    def test_verdict_posted_file_only_after_the_verdict_is_posted(self):
        # The workflow's failure step skips when this file exists, so a failing verdict is not overwritten.
        approved = json.dumps([review("bob", "APPROVED"), review("carol", "APPROVED")])
        cases = (  # (gate kwargs, exit code, file content or None)
            ({"reviews_out": approved}, 0, "success\n"),
            ({"reviews_out": "[]"}, 1, "failure\n"),
            ({"reviews_out": "[]", "pr": pull(base="release")}, 1, None),  # gate error check, not a verdict
            ({"reviews_out": "not json"}, 1, None),
            ({"reviews_out": approved, "post_fails": True}, 1, None),  # the verdict POST itself failed
        )
        for kwargs, want, content in cases:
            with self.subTest(kwargs=kwargs):
                path = os.path.join(self.dir.name, "verdict-posted")
                if os.path.exists(path):
                    os.remove(path)
                code, _, _ = self.run_gate(**kwargs, extra=["--verdict-posted", path])
                self.assertEqual(code, want)
                if content is None:
                    self.assertFalse(os.path.exists(path))
                else:
                    with open(path, encoding="utf-8") as f:
                        self.assertEqual(f.read(), content)

    def test_run_error_posts_failure_check_and_swallows_post_error(self):
        argv = self.run_argv()
        # The first error is deliberately not a gh one: the gate fails closed on anything.
        for second in ([{}], subprocess.CalledProcessError(1, "gh", stderr="post failed too")):
            with self.subTest(second=second), contextlib.redirect_stderr(io.StringIO()), \
                    mock.patch.object(gate, "gh_api", side_effect=[RuntimeError("boom"), second]) as api:
                self.assertEqual(gate.main(argv), 1)
            self.assertEqual(api.call_count, 2)
            cmd = api.call_args.args[0]
            body = json.loads(api.call_args.kwargs["body"])
            self.assertEqual(cmd[:3], ["-X", "POST", "repos/o/r/check-runs"])
            self.assertEqual((body["name"], body["head_sha"], body["status"], body["conclusion"]),
                             ("pr-risk-gate", HEAD, "completed", "failure"))
            self.assertTrue(body["output"]["summary"].startswith("gate error: "))
            self.assertIn("boom", body["output"]["summary"])
            self.assertNotIn("text", body["output"])  # no rating marker

    def test_run_unreadable_input_file_still_posts_failure_check(self):
        def bad(name):
            path = os.path.join(self.dir.name, name)
            with open(path, "w", encoding="utf-8") as f:
                f.write("{not json")
            return path

        custom = self.write("custom.json", {**POLICY, "check_name": "custom-gate"})
        good_rating = self.write("rating.json", rating())
        cases = (("rating", custom, bad("bad-rating.json"), "custom-gate"),
                 ("policy", bad("bad-policy.json"), good_rating, gate.DEFAULT_CHECK_NAME))
        for broken, policy, rating_path, name in cases:
            argv = self.run_argv(policy, rating_path)
            with self.subTest(broken=broken), contextlib.redirect_stderr(io.StringIO()), \
                    mock.patch.object(gate, "gh_api", side_effect=[[pull()], [[pull()]], [{}]]) as api:
                self.assertEqual(gate.main(argv), 1)
                self.assertEqual(api.call_count, 3)
                self.assertEqual(api.call_args.args[0][:3], ["-X", "POST", "repos/o/r/check-runs"])
                body = json.loads(api.call_args.kwargs["body"])
                self.assertEqual((body["name"], body["head_sha"], body["conclusion"]), (name, HEAD, "failure"))

    def test_is_dependabot_command_reads_every_page_and_defaults_to_false(self):
        argv = ["is-dependabot", "--repo", "o/r", "--pr", "7", "--sha", HEAD, "--base-sha", BASE, "--repo-dir", "."]
        pages = json.dumps([bot_commit(OLD)]) + json.dumps([bot_commit()])
        pushed = json.dumps([push("dependabot[bot]"), push("dependabot[bot]", OLD)])
        self.assertEqual(self.run_main(argv, [json.dumps(BOT_PR), pages, pushed])[:2], (0, "true\n"))
        mixed = json.dumps([bot_commit(OLD, author="alice")]) + json.dumps([bot_commit()])
        for outputs in ([json.dumps(BOT_PR), mixed, pushed], [json.dumps(BOT_PR), "not json"],
                        [json.dumps(BOT_PR), '{"message":"x"}', pushed], ["", ""],
                        [json.dumps(BOT_PR), pages, json.dumps([push("mallory")])], [json.dumps(BOT_PR), pages, "not json"]):
            with self.subTest(outputs=outputs):
                self.assertEqual(self.run_main(argv, list(outputs))[:2], (0, "false\n"))

    def test_cache_get_newest_run_wins_and_misses_are_silent(self):
        argv = ["rating-cache", "get", "--repo", "o/r", "--sha", HEAD, "--pr", "7", "--policy", self.policy,
                "--merge-base", BASE, "--app-id", str(APP)]
        text = gate.build_check_payload(POLICY, 7, HEAD, rating("high"), set(), False, "high", 2, merge_base=BASE)["output"]["text"]
        runs = {"check_runs": [
            {"id": 1, "name": "pr-risk-gate", "app": {"id": APP}, "output": {"text": "<!-- pr-risk-gate-rating: {} -->"}},
            {"id": 2, "name": "pr-risk-gate", "app": {"id": APP}, "output": {"text": text}},
            {"id": 3, "name": "other", "app": {"id": APP}, "output": {"text": None}},
            # Newer runs from another app, or with no app, are ignored (SPEC rule 9).
            {"id": 4, "name": "pr-risk-gate", "app": {"id": APP + 1}, "output": {"text": text.replace("high", "low")}},
            {"id": 5, "name": "pr-risk-gate", "output": {"text": text.replace("high", "low")}},
        ]}
        code, out, calls = self.run_main(argv, [json.dumps(runs)])
        self.assertEqual((code, json.loads(out)), (0, rating("high")))
        self.assertIn("&filter=all&", calls[0][0][-1])  # GitHub lists only the newest run by default
        # A later run with no rating, or with another PR's, does not hide this one: the author could re-roll it.
        other_pr = gate.build_check_payload(POLICY, 8, HEAD, rating("low"), set(), True, "low", 0, merge_base=BASE)["output"]
        later = [{"id": i, "name": "pr-risk-gate", "app": {"id": APP}, **o} for i, o in
                 ((6, {"output": {"title": "gate error", "text": None}}), (7, {}), (8, {"output": other_pr}))]
        code, out, _ = self.run_main(argv, [json.dumps({"check_runs": runs["check_runs"] + later})])
        self.assertEqual((code, json.loads(out)), (0, rating("high")))
        for bad in (json.dumps({"check_runs": []}), json.dumps({"check_runs": runs["check_runs"][:1]}),
                    json.dumps({"check_runs": runs["check_runs"][3:]}), "garbage"):
            self.assertEqual(self.run_main(argv, [bad])[:2], (0, ""))
        # Same SHA, different PR: the cached rating is not reused.
        other = [a if a != "7" else "8" for a in argv]
        self.assertEqual(self.run_main(other, [json.dumps(runs)])[:2], (0, ""))
        # Same SHA and PR, but the base moved since the rating (another merge base): a miss, so the PR is re-rated.
        moved = [a if a != BASE else OLD for a in argv]
        self.assertEqual(self.run_main(moved, [json.dumps(runs)])[:2], (0, ""))
        # Rated under another policy (the gate was upgraded): a miss, so the PR is re-rated under the new one.
        stricter = gate.build_check_payload({**POLICY, "deleted_test_risk": "medium"}, 7, HEAD, rating("high"),
                                            set(), False, "high", 2, merge_base=BASE)["output"]["text"]
        stale = {"check_runs": [{**runs["check_runs"][1], "output": {"text": stricter}}]}
        self.assertEqual(self.run_main(argv, [json.dumps(stale)])[:2], (0, ""))
        # Marker without a pr field (older run) is a miss.
        runs["check_runs"][1]["output"]["text"] = f"<!-- pr-risk-gate-rating: {json.dumps(rating('high'))} -->"
        self.assertEqual(self.run_main(argv, [json.dumps(runs)])[:2], (0, ""))
        # Marker without a verdict (rated before the verdict existed) is a miss, so the PR is re-rated.
        no_verdict = json.dumps({**rating("high", verdict=None), "pr": 7})
        runs["check_runs"][1]["output"]["text"] = f"<!-- pr-risk-gate-rating: {no_verdict} -->"
        self.assertEqual(self.run_main(argv, [json.dumps(runs)])[:2], (0, ""))
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            gate.main(argv[:6] + argv[8:])  # --pr is required
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            gate.main(argv[:10] + argv[12:])  # --merge-base is required
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            gate.main(argv[:-2])  # --app-id is required


class MergeBaseTests(unittest.TestCase):
    """rated_merge_base on real repositories: the rated diff must show every file that a merge changes."""

    def setUp(self):
        self.FILES = {"n.md": "n\n", "tools/deploy.sh": "a\nb\nc\nd\ne\n"}
        self.dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.dir.cleanup)
        self.git("init", "-q", "-b", "main")
        self.root = self.commit(self.FILES)

    def git(self, *args):
        return subprocess.run(["git", "-C", self.dir.name, "-c", "user.name=t", "-c", "user.email=t@example.invalid",
                               "-c", "commit.gpgsign=false", "-c", "core.autocrlf=false", *args],
                              check=True, capture_output=True, text=True).stdout.strip()

    def commit(self, files, *parents):
        """A commit of exactly these files; the parents default to HEAD's. Moves HEAD to it."""
        self.git("rm", "-rfq", "--cached", "--ignore-unmatch", ".")
        for path, text in files.items():
            with open(os.path.join(self.dir.name, "blob"), "w", encoding="utf-8", newline="\n") as f:
                f.write(text)
            self.git("update-index", "--add", "--cacheinfo", f"100644,{self.git('hash-object', '-w', 'blob')},{path}")
        head = self.git("commit-tree", self.git("write-tree"), "-m", "c", *[a for p in parents for a in ("-p", p)])
        self.git("update-ref", "HEAD", head)
        return head

    def run_cli(self, base, head):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = gate.main(["merge-base", "--repo-dir", self.dir.name, "--base-sha", base, "--head-sha", head])
        return code, out.getvalue().strip(), err.getvalue()

    def test_ordinary_pr(self):
        head = self.commit({**self.FILES, "x.py": "x\n"}, self.root)
        self.assertEqual(self.run_cli(self.root, head), (0, self.root, ""))
        moved = self.commit({**self.FILES, "other.md": "o\n"}, self.root)
        self.assertEqual(self.run_cli(moved, head)[:2], (0, self.root))

    def test_two_merge_bases_are_refused(self):
        evil = {".github/workflows/x.yml": "on: push\n"}
        e0 = self.commit({**self.FILES, **evil}, self.root)
        m1 = self.commit({**self.FILES, **evil, "k.md": "k\n"}, e0)
        m2 = self.commit(self.FILES, e0)
        main = self.commit({**self.FILES, "k.md": "k\n"}, m1, m2)
        head = self.commit({**self.FILES, **evil, "k.md": "k\n", "n.md": "typo\n"}, m1, m2)
        code, out, err = self.run_cli(main, head)
        self.assertEqual((code, out), (1, ""))
        self.assertIn("2 merge bases", err)
        # Merging the default branch into the PR settles it, and the diff then shows the workflow.
        fixed = self.commit({**self.FILES, **evil, "k.md": "k\n", "n.md": "typo\n"}, head, main)
        self.assertEqual(self.run_cli(main, fixed)[:2], (0, main))

    def test_edit_that_follows_a_rename_on_the_default_branch_is_refused(self):
        head = self.commit({**self.FILES, "tools/deploy.sh": "a\nb\nc\nd\nevil\n"}, self.root)
        main = self.commit({"n.md": "n\n", "ci/deploy.sh": self.FILES["tools/deploy.sh"]}, self.root)
        code, _, err = self.run_cli(main, head)
        self.assertEqual(code, 1)
        self.assertIn("files that the PR's diff does not show", err)

    def test_conflict_unrelated_history_and_unknown_commit_are_refused(self):
        ours = self.commit({**self.FILES, "n.md": "ours\n"}, self.root)
        theirs = self.commit({**self.FILES, "n.md": "theirs\n"}, self.root)
        self.assertIn("conflicts", self.run_cli(ours, theirs)[2])
        self.assertIn("0 merge bases", self.run_cli(ours, self.commit({"unrelated.md": "u\n"}))[2])
        self.assertEqual(self.run_cli(ours, HEAD)[:2], (1, ""))


class CheckNameTests(unittest.TestCase):
    def test_workflow_failure_step_uses_the_policy_check_name(self):
        # The workflow's failure step hard-codes the name; a renamed check would leave an old success standing.
        root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
        with open(os.path.join(root, "policy", "policy.json"), encoding="utf-8") as f:
            name = json.load(f)["check_name"]
        with open(os.path.join(root, ".github", "workflows", "pr-gate.yml"), encoding="utf-8") as f:
            workflow = f.read()
        self.assertEqual(name, gate.DEFAULT_CHECK_NAME)
        self.assertIn(f"check-runs?check_name={name}&", workflow)
        self.assertIn(f"-f name={name} ", workflow)


class AiApprovesWorkflowTests(unittest.TestCase):
    def test_off_by_default_and_write_only_when_on(self):
        root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
        with open(os.path.join(root, ".github", "workflows", "pr-gate.yml"), encoding="utf-8") as f:
            workflow = f.read()
        self.assertIn("        type: string\n        default: none\n", workflow)
        self.assertIn("permission-pull-requests: ${{ inputs.ai_approves != 'none' && 'write' || 'read' }}", workflow)
        self.assertIn('--ai-approves "$AI_APPROVES" --app-slug "$APP_SLUG"', workflow)
        self.assertIn("          DEPENDABOT: ${{ steps.dependabot.outputs.result }}\n", workflow)
        self.assertIn("          HASHES_VERIFIED: ${{ steps.hashes.outputs.result }}\n", workflow)

    def test_every_step_after_the_base_lookup_is_skipped_on_a_merged_pr(self):
        root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
        with open(os.path.join(root, ".github", "workflows", "pr-gate.yml"), encoding="utf-8") as f:
            steps = f.read().split("\n      - name: ")
        names = [s.split("\n")[0] for s in steps]
        rest = steps[names.index("Resolve the PR's current base") + 1:]
        self.assertEqual(len(rest), 13)
        for step in rest:
            with self.subTest(step.split("\n")[0]):
                # hit is unset when the cache step is skipped.
                self.assertRegex(step, r"\n        if: (\$\{\{ steps\.pr\.outputs\.merged != 'true' \}\}|"
                                       r"steps\.cache\.outputs\.hit == '(true|false)'|\$\{\{ \(failure\(\) .*)\n")

    def test_a_run_without_a_pr_asks_gate_py_and_a_failed_job_always_posts(self):
        root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
        with open(os.path.join(root, ".github", "workflows", "pr-gate.yml"), encoding="utf-8") as f:
            steps = f.read().split("\n      - name: ")
        base = next(s for s in steps if s.startswith("Resolve the PR's current base"))
        self.assertLess(base.index("gate.py is-merged"), base.index("no pull request is attached"))
        self.assertEqual(sum("is-merged" in s for s in steps), 1)  # not in the last step: a fork run must post its failure


class ResolveStepTests(unittest.TestCase):
    """Runs the real script of the workflow's base lookup with a fake gh."""
    GH = """#!/usr/bin/env bash
case "$2" in
  repos/o/r/pulls/50) printf '{"merged":false,"state":"open","head":{"sha":"%s"},"base":{"ref":"main"}}' "$HEAD_SHA" ;;
  repos/o/r/git/ref/heads/main) echo "$BASE" ;;
  repos/o/r/contents/.github/workflows/gate.yml?ref=main) echo "$NOW" ;;
  repos/o/r/contents/.github/workflows/gate.yml?ref=oldsha) echo "$RAN" ;;
  *) echo "no answer for $2" >&2; exit 1 ;;
esac
"""

    def resolve(self, prs, attempt=1, ran="x", now="x"):
        root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
        with open(os.path.join(root, ".github", "workflows", "pr-gate.yml"), encoding="utf-8") as f:
            step = next(s for s in f.read().split("\n      - name: ") if s.startswith("Resolve the PR's current base"))
        script = textwrap.dedent(step.split("        run: |\n")[1].split("\n\n      #")[0])
        with tempfile.TemporaryDirectory() as tmp:
            for name, text in (("gh", self.GH), ("python3", "#!/usr/bin/env bash\necho false\n")):
                with open(os.path.join(tmp, name), "w", encoding="utf-8", newline="\n") as f:
                    f.write(text)
                os.chmod(os.path.join(tmp, name), 0o755)
            output = os.path.join(tmp, "output")
            env = {**os.environ, "PATH": tmp + os.pathsep + os.environ["PATH"], "GITHUB_OUTPUT": output, "REPO": "o/r", "REPO_ID": "1",
                   "PRS": json.dumps(prs), "HEAD_SHA": HEAD, "BASE": BASE, "DEFAULT_BRANCH": "main", "GITHUB_RUN_ATTEMPT": str(attempt),
                   "GITHUB_WORKFLOW_REF": "o/r/.github/workflows/gate.yml@refs/heads/main", "GITHUB_WORKFLOW_SHA": "oldsha", "RAN": ran, "NOW": now}
            r = subprocess.run([shutil.which("bash"), "-eo", "pipefail", "-c", script], env=env, capture_output=True, text=True, check=False, timeout=60)
            with open(output, encoding="utf-8") as f:
                return r.returncode, dict(line.split("=", 1) for line in f.read().splitlines()), r.stdout

    @unittest.skipUnless(shutil.which("bash") and shutil.which("jq"), "needs bash and jq")
    def test_takes_this_repositorys_pr_and_refuses_an_old_caller(self):
        own, fork = {"number": 50, "base": {"repo": {"id": 1}}}, {"number": 7, "base": {"repo": {"id": 2}}}
        passed = {"number": "50", "base_sha": BASE}
        self.assertEqual(self.resolve([fork, own])[:2], (0, passed))
        for prs in ([fork], [], None):
            code, out, log = self.resolve(prs)
            self.assertEqual((code, out), (1, {"number": ""}))
            self.assertIn("no pull request is attached", log)
        self.assertEqual(self.resolve([own], ran="old")[0], 0)  # a first attempt asks nothing
        self.assertEqual(self.resolve([own], attempt=2)[:2], (0, passed))
        code, _, log = self.resolve([own], attempt=2, ran="old")
        self.assertEqual(code, 1)
        self.assertIn("the caller workflow changed since this run", log)

    def test_every_step_that_names_the_pr_uses_the_resolved_number(self):
        root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
        with open(os.path.join(root, ".github", "workflows", "pr-gate.yml"), encoding="utf-8") as f:
            steps = f.read().split("\n      - name: ")
        for step in steps:
            if '--pr "$PR_NUMBER"' in step:
                self.assertIn("          PR_NUMBER: ${{ steps.pr.outputs.number }}\n", step)
        self.assertNotIn("pull_requests[0]", "".join(steps))


class EgressTests(unittest.TestCase):
    def test_gate_job_blocks_egress_to_the_allow_list(self):
        # The gate job holds both keys (R5): egress is blocked except for these five endpoints.
        root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
        with open(os.path.join(root, ".github", "workflows", "pr-gate.yml"), encoding="utf-8") as f:
            workflow = f.read()
        self.assertEqual(workflow.count("egress-policy:"), 1)
        self.assertIn(
            "          egress-policy: block\n"
            "          allowed-endpoints: >\n"
            "            api.anthropic.com:443\n"
            "            api.github.com:443\n"
            "            github.com:443\n"
            "            pypi.org:443\n"
            "            registry.npmjs.org:443\n"
            "\n",
            workflow,
        )
        self.assertIn('CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC: "1"', workflow)


if __name__ == "__main__":
    unittest.main()
