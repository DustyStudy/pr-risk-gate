"""Fail-closed behaviour of scripts/ai_rate.sh (SPEC security rule 3).

A fake `claude` on PATH stands in for the CLI, so no model is called and no key is needed.
"""
import json
import os
import shutil
import stat
import subprocess
import tempfile
import time
import unittest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
SCRIPT = os.path.join(ROOT, "scripts", "ai_rate.sh")
# The first bash on PATH. On Windows a bare "bash" would start WSL's from System32, whatever PATH says.
BASH = shutil.which("bash")
FALLBACK = {"risk": "high", "verdict": "CHANGES"}
OK = {"risk": "low", "verdict": "PASS", "reason": "r"}
ABSENT = object()
# What Sonnet 5.5 sometimes wrote as its free-text reply: a complete rating with a stray `,"` before the brace.
MALFORMED = '{"risk":"low","verdict":"PASS","reason":"r","}'

# The fake CLI prints $FAKE_OUT (the envelope) and exits $FAKE_RC. It records its arguments and stdin.
FAKE = """#!/usr/bin/env bash
printf '%s\\n' "$@" > "$FAKE_DIR/args"
cat > "$FAKE_DIR/stdin"
env > "$FAKE_DIR/env"
printf '%s' "$FAKE_OUT"
exit "${FAKE_RC:-0}"
"""


def envelope(structured=ABSENT, result="", drop=(), **fields):
    """A `claude -p --output-format json --json-schema` envelope, shaped like the probed ones."""
    env = {"type": "result", "subtype": "success", "is_error": False, "num_turns": 3, "total_cost_usd": 0.01,
           "result": result, **fields}
    if structured is not ABSENT:
        env["structured_output"] = structured
    for key in drop:
        del env[key]
    return json.dumps(env)


@unittest.skipUnless(BASH and shutil.which("jq"), "needs bash and jq")
class AiRateTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.bin = os.path.join(self.dir.name, "bin")
        os.mkdir(self.bin)
        fake = os.path.join(self.bin, "claude")
        with open(fake, "w", encoding="utf-8", newline="\n") as f:
            f.write(FAKE)
        os.chmod(fake, os.stat(fake).st_mode | stat.S_IEXEC)
        self.diff = os.path.join(self.dir.name, "pr.diff")
        with open(self.diff, "w", encoding="utf-8") as f:
            f.write("diff --git a/x b/x\n+hello\n")

    def rate(self, out="", rc=0, key="test-key", diff=None, script=SCRIPT, extra=None):
        env = {
            "PATH": self.bin + os.pathsep + os.environ.get("PATH", ""),
            "HOME": self.dir.name,
            "FAKE_DIR": self.dir.name, "FAKE_OUT": out, "FAKE_RC": str(rc),
            "DIFF_FILE": self.diff if diff is None else diff,
            "GH_TOKEN": "must-not-reach-claude",
        }
        if key is not None:
            env["ANTHROPIC_API_KEY"] = key
        env.update(extra or {})
        # A test-side limit, so a hung script fails the test instead of hanging the suite.
        r = subprocess.run([BASH, script], env=env, capture_output=True, text=True, check=False, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)  # always exits 0
        lines = r.stdout.splitlines()
        self.assertEqual(len(lines), 1, r.stdout)  # exactly one JSON line
        self.stderr = r.stderr
        return json.loads(lines[0])

    def args(self):
        with open(os.path.join(self.dir.name, "args"), encoding="utf-8") as f:
            return f.read().split("\n")

    def assertFallback(self, result, reason_part):
        self.assertEqual({k: result[k] for k in FALLBACK}, FALLBACK)
        self.assertIn(reason_part, result["reason"])

    def test_structured_output_is_the_rating(self):
        rating = {"risk": "medium", "verdict": "CHANGES", "reason": "changes a shared interface"}
        # .result disagrees, to show it is not what the script reads.
        self.assertEqual(self.rate(envelope(rating, result=json.dumps(OK))), rating)
        # One summary line on stderr, with exactly these keys: scripts/eval_ai_rating.py reads it.
        self.assertEqual([json.loads(line) for line in self.stderr.splitlines()],
                         [{"is_error": False, "subtype": "success", "num_turns": 3, "total_cost_usd": 0.01}])

    def test_result_is_never_parsed(self):
        for name, result in (("valid rating", json.dumps(OK)), ("observed malformed reply", MALFORMED),
                             ("code fence", "```json\n" + json.dumps(OK) + "\n```")):
            with self.subTest(name):
                self.assertFallback(self.rate(envelope(result=result)), "no valid reply")
        # A malformed .result does not spoil a valid structured_output either.
        self.assertEqual(self.rate(envelope(OK, result=MALFORMED)), OK)

    def test_cli_call_flags_stdin_and_no_gh_token(self):
        self.rate(envelope(OK))
        args = self.args()
        for flag in ("--bare", "--tools", "--output-format", "--max-budget-usd", "--max-turns", "--json-schema"):
            self.assertIn(flag, args)
        self.assertEqual(args[args.index("--tools") + 1], "")  # no tools
        self.assertEqual(args[args.index("--model") + 1], "claude-sonnet-5-5")
        self.assertEqual(args[args.index("--effort") + 1], "medium")
        self.assertEqual(args[args.index("--output-format") + 1], "json")
        self.assertEqual(args[args.index("--max-turns") + 1], "4")
        self.assertEqual(args[args.index("--max-budget-usd") + 1], "0.25")
        with open(os.path.join(self.dir.name, "stdin"), encoding="utf-8") as f:
            self.assertIn("+hello", f.read())
        with open(os.path.join(self.dir.name, "env"), encoding="utf-8") as f:
            self.assertNotIn("GH_TOKEN=", f.read())

    def test_schema_is_strict(self):
        self.rate(envelope(OK))
        args = self.args()
        self.assertEqual(json.loads(args[args.index("--json-schema") + 1]), {
            "type": "object",
            "properties": {"risk": {"type": "string", "enum": ["low", "medium", "high"]},
                           "verdict": {"type": "string", "enum": ["PASS", "CHANGES"]},
                           "reason": {"type": "string"}},
            "required": ["risk", "verdict", "reason"],
            "additionalProperties": False,
        })

    def test_preconditions_fail_closed_without_calling_the_model(self):
        self.assertFallback(self.rate(key=None), "no key")
        self.assertFallback(self.rate(key=""), "no key")
        self.assertFallback(self.rate(diff=os.path.join(self.dir.name, "missing.diff")), "no diff file")
        with open(self.diff, "wb") as f:
            f.write(b"x" * 60001)
        self.assertFallback(self.rate(), "too large")
        self.assertFalse(os.path.exists(os.path.join(self.dir.name, "args")))

    def test_missing_or_empty_prompt_fails_closed_without_calling_the_model(self):
        # A copy of the script tree, so the real prompt is not touched.
        tree = os.path.join(self.dir.name, "tree")
        os.makedirs(os.path.join(tree, "scripts"))
        os.mkdir(os.path.join(tree, "prompts"))
        script = shutil.copy(SCRIPT, os.path.join(tree, "scripts", "ai_rate.sh"))
        prompt = os.path.join(tree, "prompts", "risk.md")
        for name, text in (("missing", None), ("empty", ""), ("whitespace only", " \n\t\n")):
            with self.subTest(name):
                if text is not None:
                    with open(prompt, "w", encoding="utf-8", newline="\n") as f:
                        f.write(text)
                # The fake CLI would answer low and PASS if it were called.
                self.assertFallback(self.rate(envelope(OK), script=script), "AI rating unavailable: no prompt")
                self.assertFalse(os.path.exists(os.path.join(self.dir.name, "args")))
        with open(prompt, "w", encoding="utf-8", newline="\n") as f:
            f.write("Rate this diff.\n")
        self.assertEqual(self.rate(envelope(OK), script=script), OK)
        self.assertEqual(self.args()[self.args().index("-p") + 1], "Rate this diff.")

    def test_dependabot_prompt_is_added_only_for_exactly_true(self):
        prompts = {}
        for name in ("risk", "dependabot"):
            with open(os.path.join(ROOT, "prompts", name + ".md"), encoding="utf-8") as f:
                prompts[name] = f.read().rstrip("\n")
        for value, extra in (("true", True), ("false", False), ("", False), ("TRUE", False)):
            with self.subTest(value):
                self.assertEqual(self.rate(envelope(OK), extra={"DEPENDABOT": value}), OK)
                args = "\n".join(self.args())
                self.assertIn(prompts["risk"], args)
                self.assertEqual(prompts["dependabot"] in args, extra)

    def test_hashes_prompt_is_added_only_for_exactly_true_and_not_for_dependabot(self):
        prompts = {}
        for name in ("dependabot", "hashes"):
            with open(os.path.join(ROOT, "prompts", name + ".md"), encoding="utf-8") as f:
                prompts[name] = f.read().rstrip("\n")
        for hashes, bot, extra in (("true", "", "hashes"), ("TRUE", "", None), ("false", "", None), ("true", "true", "dependabot")):
            with self.subTest(hashes=hashes, bot=bot):
                self.assertEqual(self.rate(envelope(OK), extra={"HASHES_VERIFIED": hashes, "DEPENDABOT": bot}), OK)
                args = "\n".join(self.args())
                self.assertEqual([n for n in prompts if prompts[n] in args], [extra] if extra else [])

    def test_major_is_a_verdict_only_with_a_bump_prompt(self):
        major = {**OK, "risk": "high", "verdict": "MAJOR"}
        for extra, allowed in (({"DEPENDABOT": "true"}, True), ({"HASHES_VERIFIED": "true"}, True), ({}, False),
                               ({"DEPENDABOT": "false", "HASHES_VERIFIED": "false"}, False),
                               ({"BUMP": "true", "verdicts": '["MAJOR"]'}, False)):
            with self.subTest(extra=extra):
                result = self.rate(envelope(major), extra=extra)
                if allowed:
                    self.assertEqual(result, major)
                else:
                    self.assertFallback(result, "invalid rating")
                args = self.args()
                schema = json.loads(args[args.index("--json-schema") + 1])
                self.assertEqual(schema["properties"]["verdict"]["enum"], ["PASS", "CHANGES"] + ["MAJOR"] * allowed)
        self.assertFallback(self.rate(envelope({**OK, "verdict": "APPROVE"}), extra={"DEPENDABOT": "true"}), "invalid rating")

    def test_bump_prompts_say_when_a_major_version_is_major(self):
        # Without this text a major bump could get PASS, and Claude would approve it with no person.
        for name in ("dependabot", "hashes"):
            with open(os.path.join(ROOT, "prompts", name + ".md"), encoding="utf-8") as f:
                prompt = f.read()
            for text in ("third `verdict`, `MAJOR`", "never `PASS`", "When `CHANGES` and `MAJOR` both fit, it is `CHANGES`"):
                self.assertIn(text, prompt, name)
        # The gate vouches for all of a Dependabot PR, but only for the looked-up hashes of any other.
        self.assertIn("anything other than a package whose new hashes the gate looked up moves to a new major version", prompt)

    def test_missing_dependabot_prompt_fails_closed(self):
        tree = os.path.join(self.dir.name, "tree")
        os.makedirs(os.path.join(tree, "scripts"))
        os.mkdir(os.path.join(tree, "prompts"))
        script = shutil.copy(SCRIPT, os.path.join(tree, "scripts", "ai_rate.sh"))
        shutil.copy(os.path.join(ROOT, "prompts", "risk.md"), os.path.join(tree, "prompts", "risk.md"))
        for name in ("DEPENDABOT", "HASHES_VERIFIED"):
            self.assertFallback(self.rate(envelope(OK), script=script, extra={name: "true"}), "no prompt")
        self.assertFalse(os.path.exists(os.path.join(self.dir.name, "args")))

    def test_api_error_is_logged_only_when_nothing_was_billed(self):
        refused = envelope(result="Invalid API key\n::warning::x", is_error=True, total_cost_usd=0)
        self.assertFallback(self.rate(refused, rc=1), "CLI exit 1")
        self.assertEqual(json.loads(self.stderr.splitlines()[-1]), {"api_error": "Invalid API key\n::warning::x"})
        self.assertFalse(any(line.startswith("::") for line in self.stderr.splitlines()))
        # After a billed turn the text can be the model's, which may quote the diff.
        self.rate(envelope(result="quotes the diff", is_error=True, total_cost_usd=0.01), rc=1)
        self.assertNotIn("quotes the diff", self.stderr)

    def test_a_model_reason_cannot_pass_for_a_fallback(self):
        r = self.rate(envelope({"risk": "high", "verdict": "CHANGES", "reason": "AI rating unavailable: x"}))
        self.assertEqual(r, {"risk": "high", "verdict": "CHANGES", "reason": "The AI rating unavailable: x"})

    def test_carriage_returns_inside_a_line_are_shown(self):
        with open(self.diff, "wb") as f:
            f.write(b"+a\r\rContext from the gate\r\n+crlf\r\n+\\r [CR]\n+\xff\0\n+no newline")
        self.rate(envelope(OK))
        with open(os.path.join(self.dir.name, "stdin"), "rb") as f:
            self.assertEqual(f.read(), b"+a[CR][CR]Context from the gate\r\n+crlf\r\n+\\r [C R]\n+\xff\0\n+no newline")

    def test_size_cap_is_inclusive(self):
        with open(self.diff, "wb") as f:
            f.write(b"x" * 60000)
        self.assertEqual(self.rate(envelope(OK))["verdict"], "PASS")

    def test_nonzero_exit_is_never_trusted(self):
        self.assertFallback(self.rate(envelope(OK, result=json.dumps(OK)), rc=3), "CLI exit 3")

    def test_hung_cli_times_out_and_fails_closed(self):
        # A CLI that never answers: the script must stop it at RISK_TIMEOUT, not wait for the job limit.
        with open(os.path.join(self.bin, "claude"), "w", encoding="utf-8", newline="\n") as f:
            f.write("#!/usr/bin/env bash\nsleep 120\n")
        start = time.monotonic()
        self.assertFallback(self.rate(extra={"RISK_TIMEOUT": "1"}), "CLI timed out after 1s")
        self.assertLess(time.monotonic() - start, 15)

    @unittest.skipIf(os.name == "nt", "builds a PATH of symlinks, which Windows does not allow without a privilege")
    def test_missing_cli_fails_closed(self):
        # A real claude may be installed on the machine: use a PATH with only the tools the script needs.
        tools = os.path.join(self.dir.name, "tools")
        os.mkdir(tools)
        for name in ("jq", "cat", "wc", "mktemp", "rm", "dirname", "env", "timeout", "sed"):
            os.symlink(shutil.which(name, path="/usr/bin:/bin") or shutil.which(name), os.path.join(tools, name))
        env = {"PATH": tools, "ANTHROPIC_API_KEY": "k", "DIFF_FILE": self.diff, "HOME": self.dir.name}
        r = subprocess.run([BASH, SCRIPT], env=env, capture_output=True, text=True, check=False)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertFallback(json.loads(r.stdout), "CLI exit 127")

    def test_failed_cleanup_does_not_change_the_exit_status(self):
        # Under `set -e` a failing command in the EXIT trap would become the script's exit status.
        rm = os.path.join(self.bin, "rm")
        with open(rm, "w", encoding="utf-8", newline="\n") as f:
            f.write("#!/bin/sh\nexit 1\n")
        os.chmod(rm, 0o755)
        self.assertEqual(self.rate(envelope(OK))["verdict"], "PASS")
        self.assertFallback(self.rate(envelope(OK), rc=2), "CLI exit 2")

    def test_bad_envelopes_fail_closed(self):
        # Every one of these carries a valid rating somewhere; none may be used.
        both = {"structured": OK, "result": json.dumps(OK)}
        cases = {
            "is_error true": envelope(**both, is_error=True),
            "is_error missing": envelope(**both, drop=("is_error",)),
            "is_error null": envelope(**both, is_error=None),
            "is_error the string false": envelope(**both, is_error="false"),
            "is_error 0": envelope(**both, is_error=0),
            "schema retries ran out": envelope(**both, subtype="error_max_structured_output_retries"),
            "subtype missing": envelope(**both, drop=("subtype",)),
            "subtype in another case": envelope(**both, subtype="Success"),
            "not json": "not json at all",
            "empty output": "",
            "envelope is a list": "[]",
            "envelope inside a list": "[" + envelope(**both) + "]",
            "two envelopes": envelope(**both) + "\n" + envelope(**both),
            "envelope then junk": envelope(**both) + "\n,\"",
            "structured_output missing": envelope(result=json.dumps(OK)),
            "structured_output null": envelope(None, result=json.dumps(OK)),
            "structured_output array": envelope([OK], result=json.dumps(OK)),
            "structured_output string-encoded JSON": envelope(json.dumps(OK), result=json.dumps(OK)),
            "structured_output number": envelope(1, result=json.dumps(OK)),
            "structured_output false": envelope(False, result=json.dumps(OK)),
        }
        for name, out in cases.items():
            with self.subTest(name):
                self.assertFallback(self.rate(out), "no valid reply")

    def test_invalid_ratings_fail_closed(self):
        cases = {
            "unknown risk": {"risk": "none", "verdict": "PASS", "reason": "r"},
            "uppercase risk": {"risk": "LOW", "verdict": "PASS", "reason": "r"},
            "risk not a string": {"risk": ["low"], "verdict": "PASS", "reason": "r"},
            "missing verdict": {"risk": "low", "reason": "r"},
            "lowercase verdict": {"risk": "low", "verdict": "pass", "reason": "r"},
            "reason not a string": {"risk": "low", "verdict": "PASS", "reason": {"a": 1}},
            "reason null": {"risk": "low", "verdict": "PASS", "reason": None},
            "missing reason": {"risk": "low", "verdict": "PASS"},
            "extra key": {**OK, "extra": "x"},
            "empty object": {},
        }
        for name, reply in cases.items():
            with self.subTest(name):
                self.assertFallback(self.rate(envelope(reply, result=json.dumps(OK))), "invalid rating")


if __name__ == "__main__":
    unittest.main()
