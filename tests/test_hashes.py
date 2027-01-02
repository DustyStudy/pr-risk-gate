import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts"))
import hashes

A, B, C, EVIL = (c * 64 for c in "abce")
PYPI = {"https://pypi.org/pypi/docutils/0.23/json": [(A, False)], "https://pypi.org/pypi/docutils/0.23.1/json": [(B, False), (C, False)],
        "https://pypi.org/pypi/bad/1.0/json": [(A, True)]}
BINS = {"semver": {"semver": "bin/semver.js"}, "@types/node": "./cli.js"}
NPM = {"https://registry.npmjs.org/semver/7.6.3": ("semver", "7.6.3", "sha512-good"),
       "https://registry.npmjs.org/@types%2Fnode/22.0.0": ("@types/node", "22.0.0", "sha512-types")}
OLD = f"docutils==0.23 \\\n    --hash=sha256:{A}\n    # via readme-renderer\n"
NEW = f"docutils==0.23.1 \\\n    --hash=sha256:{B} \\\n    --hash=sha256:{C}\n    # via readme-renderer\n"


def fetch(url):
    if url in PYPI:
        return {"urls": [{"digests": {"sha256": h}, "yanked": y} for h, y in PYPI[url]]}
    name, version, integrity = NPM[url]  # KeyError stands in for a 404
    return {"name": name, "version": version, "dist": {"integrity": integrity}, "bin": BINS[name]}


def lock(version=3, **packages):
    entries = {"": {"name": "app"}}
    entries.update(packages.pop("entries", {}))
    return json.dumps({"lockfileVersion": version, "packages": entries, **packages})


def entry(name="semver", version="7.6.3", integrity="sha512-good", **extra):
    return {"version": version, "resolved": f"https://registry.npmjs.org/{name}/-/x.tgz", "integrity": integrity, **extra}


def check(*files):
    """True, False, or "unverifiable" for anything that main() turns into false."""
    try:
        return hashes.verified(files, fetch)
    except (hashes.Unverifiable, LookupError):
        return "unverifiable"


class RequirementsTests(unittest.TestCase):
    def test_published_hashes_pass(self):
        for name, head in {"bump": NEW, "one of two files": NEW.replace(f" \\\n    --hash=sha256:{C}", ""),
                           "other spelling of the name": NEW.replace("docutils", "Docutils"),
                           "extra and marker": NEW.replace("==0.23.1", '[x]==0.23.1 ; python_version >= "3.10"')}.items():
            with self.subTest(name):
                self.assertIs(check(("r.txt", OLD, head)), True)
        self.assertIs(check(("r.txt", "", NEW)), True)

    def test_anything_else_does_not(self):
        cases = {
            "nothing new": OLD,
            "wrong hash": NEW.replace(B, EVIL),
            "one wrong hash of two": NEW.replace(C, EVIL),
            "hash of another version": NEW.replace(B, A),
            "yanked": f"bad==1.0 --hash=sha256:{A}\n",
            "no such release": NEW.replace("0.23.1", "9.9"),
            "no hash": NEW + "evil==1.0\n",
            "not pinned": NEW + f"evil>=1.0 --hash=sha256:{A}\n",
            "url": NEW + f"evil @ https://evil.example/x.whl --hash=sha256:{A}\n",
            "new index": "--index-url https://evil.example\n" + NEW,
            "included file": NEW + "-r other.txt\n",
            "weaker hash": NEW + "evil==1.0 --hash=md5:" + "a" * 32 + "\n",
            "option after the hashes": NEW.replace(C, C + " --config-settings=x=y"),
            **{f"after the marker: {x[:14]}": NEW.replace("==0.23.1", f'==0.23.1 ; python_version > "3" {x}') for x in (
                f"--hash sha256:{EVIL}", f"--has=sha256:{EVIL}", f"--hash=sha512:{EVIL * 2}", "--config-settings=a=b", "-r x")},
            "option in the extras": NEW.replace("==0.23.1", "[x --pre]==0.23.1"),
            "variable in the marker": NEW.replace("==0.23.1", "==0.23.1 ; ${X}"),
            # pip splits lines on this character, so the comment is over there.
            "line separator in a comment": NEW + "# via x\u2028evil==1.0\n",
            "vertical tab in a comment": NEW + "# via x\x0bevil==1.0\n",
            "other encoding": "# coding: utf-7\n" + NEW,
            # A comment ends a continuation, so pip reads the second line on its own.
            "comment inside a continuation": NEW + "docutils==0.23.1 \\\n# x \\\nevil==1.0\n",
        }
        for name, head in cases.items():
            with self.subTest(name):
                self.assertIsNot(check(("r.txt", OLD, head)), True)

    def test_a_utf8_coding_comment_hides_nothing(self):
        for line, want in (("# -*- coding: utf-8 -*-", False), ("# coding=UTF-8", False), ("# coding:  utf-8", False),
                           ("# coding: utf-7", True), ("# coding:utf-16", True)):
            with self.subTest(line):
                self.assertIs(hashes.may_hold_pip_hashes(line + "\nx = 1\n"), want)


class NpmTests(unittest.TestCase):
    def test_published_hashes_pass(self):
        base = lock(entries={"node_modules/semver": entry(version="7.6.2", integrity="sha512-old")})
        for name, entries in {"bump": {"node_modules/semver": entry()},
                              "its own commands": {"node_modules/semver": entry(bin={"semver": "./bin/semver.js"}),
                                                   "node_modules/@types/node": entry("@types/node", "22.0.0", "sha512-types", bin={"node": "cli.js"})},
                              "scoped": {"node_modules/@types/node": entry("@types/node", "22.0.0", "sha512-types")},
                              "nested": {"node_modules/a/node_modules/semver": entry()}}.items():
            with self.subTest(name):
                self.assertIs(check(("web/package-lock.json", base, lock(entries=entries))), True)

    def test_anything_else_does_not(self):
        good = {"node_modules/semver": entry()}
        cases = {
            "only a removal": lock(),
            "wrong hash": lock(entries={"node_modules/semver": entry(integrity="sha512-evil")}),
            "no hash": lock(entries={**good, "node_modules/b": {"version": "1.0.0", "resolved": "https://registry.npmjs.org/b"}}),
            "two hashes": lock(entries={"node_modules/semver": entry(integrity="sha512-good sha512-evil")}),
            "another command": lock(entries={"node_modules/semver": entry(bin={"semver": "bin/semver.js", "eslint": "bin/semver.js"})}),
            "another file for the command": lock(entries={"node_modules/semver": entry(bin={"semver": "index.js"})}),
            "other host": lock(entries={"node_modules/semver": entry(resolved="https://evil.example/x.tgz")}),
            "host with the registry as a prefix": lock(entries={"node_modules/semver": entry(resolved="https://registry.npmjs.org.evil.example/x")}),
            "another package under this name": lock(entries={"node_modules/lodash": entry(name="semver")}),
            "alias": lock(entries={"node_modules/lodash": {**entry(), "name": "semver"}}),
            "link to a registry address": lock(entries={"node_modules/semver": entry(link=True)}),
            "bundled": lock(entries={"node_modules/semver": entry(inBundle=True)}),
            "link": lock(entries={**good, "node_modules/b": {"resolved": "b", "link": True}}),
            "workspace": lock(entries={**good, "packages/b": {"version": "1.0.0"}}),
            "path in the name": lock(entries={"node_modules/../semver": entry()}),
            "older lock file": lock(version=2, entries=good),
            "second tree": lock(entries=good, dependencies={}),
            "not JSON": "{", "not an object": "[]",
        }
        for name, head in cases.items():
            with self.subTest(name):
                self.assertIsNot(check(("package-lock.json", lock(), head)), True)

    def test_one_bad_file_spoils_the_rest(self):
        good = ("package-lock.json", lock(), lock(entries={"node_modules/semver": entry()}))
        self.assertIs(check(good, ("r.txt", OLD, NEW), ("README.md", "a", "b")), True)
        others = {"wrong hash": NEW.replace(B, EVIL), "space form": f"evil==1.0 --hash sha256:{EVIL}\n",
                  "short form": f"evil==1.0 --ha=md5:{EVIL}\n", "split option": f"evil==1.0 --\\\nhash=md5:{EVIL}\n",
                  "split with backslashes on both lines": f"evil==1.0 --\\\n\\hash=md5:{EVIL}\n",
                  "quoted option": f"""evil==1.0 -"-hash=sha256"":"{EVIL}\n""", "quoted dash": f"evil==1.0 '-'-hash=md5:{EVIL}\n",
                  "escaped dash": f"evil==1.0 \\-\\-hash=md5:{EVIL}\n",
                  "UTF-16": "".join(c + "\0" for c in f"evil==1.0 --hash=sha256:{EVIL}\n"),
                  "two continuations in a row": f"evil==1.0 -\\\n\\\n-hash=sha2\\\n\\\n56:{EVIL}\n",
                  "Latin-1 line end": f"evil==1.0 -\\\udc85-hash=sha2\\\udc8556:{EVIL}\n",
                  "UTF-16 with a line end of its own": "\udcff\udcfe" + "a\0=\0=\0001\0 \0-\0-\0\\\0\x28\x20h\0a\0s\0h\0",
                  "UTF-32": "\0\0\udcfe\udcff", "coding comment": "# coding: utf-7\nevil==1.0 +AC0ALQ-hash\n"}
        for name, text in others.items():
            with self.subTest(name):
                self.assertIsNot(check(good, ("dev.lock", "", text)), True)

    def test_a_long_hostile_line_is_read_in_time(self):
        start = time.monotonic()
        for text in ("a" * 50000, "a==1 ;" + " a" * 50000, "a==1 ; " + "a" * 50000, "a==1" + " --hash=sha256:" + "a" * 50000,
                     "\\" * 50000 + "x", "\\\n" * 50000 + "x", "#" + "coding" * 10000):
            self.assertIsNot(check(("r.txt", "", text + "\n--hash=")), True)
        self.assertLess(time.monotonic() - start, 20)


class CliTests(unittest.TestCase):
    def test_reads_both_commits_and_prints_false_on_any_error(self):
        with tempfile.TemporaryDirectory() as repo:
            def git(*args):
                return subprocess.run(["git", "-C", repo, "-c", "user.name=t", "-c", "user.email=t@example.com",
                                       "-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null", *args],
                                      check=True, capture_output=True, text=True).stdout.strip()

            def commit(files):
                for name, data in files.items():
                    with open(os.path.join(repo, name), "wb") as f:
                        f.write(data)
                git("add", "-A")
                git("commit", "-q", "-m", "c")
                return git("rev-parse", "HEAD")

            def run(base, head, fetcher=fetch):
                out = io.StringIO()
                with mock.patch.object(hashes, "fetch_json", fetcher), contextlib.redirect_stdout(out), \
                        contextlib.redirect_stderr(io.StringIO()):
                    self.assertEqual(hashes.main(["--repo-dir", repo, "--base", base, "--head", head]), 0)
                return out.getvalue()

            git("init", "-q", "-b", "main")
            git("config", "core.autocrlf", "false")
            first = commit({"r.txt": OLD.encode(), "logo.png": b"\xff\xd8"})
            second = commit({"r.txt": NEW.encode(), "logo.png": b"\xff\xff", "[r].md": b"x"})
            third = commit({"r.lock": NEW.encode() + b"# \xff\n"})
            self.assertEqual(run(first, second), "true\n")
            self.assertEqual(run(second, second), "false\n")
            self.assertEqual(run(first, third), "false\n")
            self.assertEqual(run(first, "f" * 40), "false\n")
            self.assertEqual(run(first, second, mock.Mock(side_effect=OSError("offline"))), "false\n")
            self.assertEqual(run(first, second, lambda url: []), "false\n")


if __name__ == "__main__":
    unittest.main()
