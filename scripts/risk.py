"""Deterministic PR risk rating. See SPEC.md."""
import argparse
import functools
import io
import json
import posixpath
import re
import subprocess
import sys

LEVELS = ["low", "medium", "high"]
# Compared in lower case, like the path rules.
TEST_DIR_GLOBS = ["**/tests/**", "**/test/**", "**/__tests__/**", "**/*.tests/**"]
SPEC_GLOBS = [f"**/*_spec.{ext}" for ext in ("rb", "lua", "cr", "js", "jsx", "ts", "tsx")]  # not openapi_spec.yaml
TEST_NAME_GLOBS = ["**/test_*.py", "**/tests.py", "**/*_test.*", *SPEC_GLOBS, "**/*.spec.*", "**/*.test.*"]
# Case matters here: Latest.java is not a test.
TEST_CASED_GLOBS = [f"**/*{suffix}.{ext}" for suffix in ("Test", "Tests") for ext in ("java", "kt", "cs", "swift", "php")]
# Names that one runner picks up alike. A test renamed out of its group may no longer run.
TEST_NAME_GROUPS = [["**/test_*.py", "**/*_test.py", "**/tests.py"], ["**/*.spec.*"], ["**/*.test.*"], ["**/*_test.*"],
                    SPEC_GLOBS, TEST_CASED_GLOBS]
JS_EXTENSIONS = ("js", "jsx", "mjs", "cjs", "ts", "tsx", "mts", "cts")
COMMENT_STARTS = ("#", "//", "/*")
# "#" starts an attribute, a directive or a private field here: #[test], #include. In PHP only "#[" does.
HASH_IS_CODE = (*JS_EXTENSIONS, "rs", "c", "h", "cc", "cpp", "cxx", "hpp", "cs", "swift", "m", "mm")
# Bidirectional controls, Unicode tag characters, and line ends that git does not know but JavaScript or YAML does:
# what a person sees is not what runs, or what the AI reads. Then characters that show as nothing and can carry data or
# change a name. Ordinary text holds some of those, so they count only where it does not put them: the joiners inside an
# ASCII word, two variation selectors in a row, and so on.
HIDDEN = re.compile(
    "[\u0085\u2028\u2029\u202a-\u202e\u2066-\u206f\U000e0000-\U000e00ff\U000e01f0-\U000e0fff]"
    "|[\u115f\u1160\u3164\uffa0]"  # Hangul fillers: valid in a JavaScript name
    "|[\ufe00-\ufe0f\U000e0100-\U000e01ef]{2}"
    "|(?<![\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\U00020000-\U0003ffff])[\U000e0100-\U000e01ef]"  # normal after a Han character
    # Two different ones. Machine translation leaves the same one twice.
    "|(?P<zw>[\u200b-\u200d\u2060-\u2064\ufeff])(?!(?P=zw))[\u200b-\u200d\u2060-\u2064\ufeff]"
    # Three in a row that are not all the same, of any kind. The same one twice after an emoji is what translation leaves.
    "|(?!(?P<one>.)(?P=one)(?P=one)|\ufe0f(?P<two>.)(?P=two))"
    "[\u00ad\u034f\u061c\u17b4\u17b5\u180b-\u180f\u200b-\u200f\u2060-\u2065\ufe00-\ufe0f\ufeff\ufff9-\ufffb\U0001bca0-\U0001bca3\U0001d173-\U0001d17a]{3}"
    "|(?<=[0-9A-Za-z_$])[\u200c\u200d]+(?=[\x00-\x7f\u034f\u17b4\u17b5\u180b-\u180d\u180f\ufe00-\ufe0f]|$)"
    "|(?<=[0-9A-Za-z_$])[\ufe00-\ufe0f](?!\u20e3)"  # with U+20E3 it is a keycap emoji
    "|(?<=[0-9A-Za-z_$])[\u034f\u17b4\u17b5\u180b-\u180d\u180f]")
NOT_UTF8 = re.compile("[\udc80-\udcff]")  # how git_diff decodes a byte that is not UTF-8
LFS_OID = re.compile(r"oid sha256:[0-9a-f]{64}\s*")
# A file of one of these types is read, not run. Moving it to any other name can make code of text rated as text.
PROSE_EXTENSIONS = ("txt", "text", "md", "markdown", "rst", "adoc", "log", "csv")
PASSIVE_EXTENSIONS = (*PROSE_EXTENSIONS, "example", "sample", "template", "tmpl", "dist", "bak", "orig", "old", "tmp", "disabled")
PAGE_EXTENSIONS = ("html", "mdx")  # a page can run a script, so a text file must not turn into one unseen
PASSIVE_NAMES = ("license", "notice", "copying", "readme", "authors", "changelog")
# Formats that hold any byte by chance. By name: content could be made to look binary and still run.
BINARY_EXTENSIONS = ("png", "jpg", "jpeg", "gif", "webp", "avif", "heic", "ico", "icns", "bmp", "tif", "tiff", "psd", "woff", "woff2",
                     "ttc", "ttf", "otf", "eot", "pdf", "doc", "xls", "ppt", "docx", "xlsx", "pptx", "odt", "ods", "odp", "zip", "tar", "gz",
                     "tgz", "bz2", "xz", "zst", "lz4", "br", "7z", "rar", "mp3", "mp4", "m4a", "mov", "avi", "mpg", "webm", "ogg",
                     "opus", "aac", "wav", "flac", "sqlite", "db", "parquet", "npy", "npz", "h5", "onnx", "pcap", "mo", "der",
                     "cer", "gpg", "cur", "bin", "dat")
HUNK = re.compile(r"@@ -\d+(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")


# The caches hold what comes from the policy and from constants only.
@functools.cache
def glob_regex(pattern):
    parts = pattern.split("/")
    rx = ""
    for i, seg in enumerate(parts):
        last = i == len(parts) - 1
        if seg == "**":
            rx += ".*" if last else "(?:.*/)?"
        else:
            rx += "".join("[^/]*" if c == "*" else re.escape(c) for c in seg)
            rx += "" if last else "/"
    return re.compile(rx, re.DOTALL)


def match_glob(path, pattern):
    return glob_regex(pattern).fullmatch(path) is not None


@functools.cache
def rule_regex(globs):
    return re.compile("|".join(f"(?:{glob_regex(g.casefold()).pattern})" for g in globs), re.DOTALL)


def rule_hit(rule, path, aliases):
    """True if the path rule covers path, or a name that a symlink gives it. Path rules ignore case.

    p + "/": a symlink at the directory itself (.claude -> docs/x) brings in files that dir/** would match.
    """
    rx = rule_regex(tuple(rule["globs"]))
    return any(rx.fullmatch(q) for p in (path, *aliases.get(path, ())) for q in (p.casefold(), p.casefold() + "/"))


def extension(path):
    """The extension in lower case, or None."""
    stem, dot, ext = path.rpartition("/")[2].lower().rpartition(".")
    return ext if dot and stem else None


def is_passive(path):
    return extension(path) in PASSIVE_EXTENSIONS or path.rpartition("/")[2].lower() in PASSIVE_NAMES


def gains_a_type(old, new):
    """True if the text, page or binary at old can do more under the name new. The diff of a rename or a symlink hides it."""
    if is_passive(new):
        return False
    return is_passive(old) or any(extension(old) in group and extension(new) not in group for group in (PAGE_EXTENSIONS, BINARY_EXTENSIONS))


def is_test_name(path):
    return (any(match_glob(path.lower(), g) for g in TEST_NAME_GLOBS)
            or any(match_glob(path, g) for g in TEST_CASED_GLOBS))


def in_test_dir(path):
    return any(match_glob(path.lower(), g) for g in TEST_DIR_GLOBS)


def is_test_path(path):
    return is_test_name(path) or in_test_dir(path)


def still_a_test(old, new):
    """False if a test renamed from old to new may no longer run: it left the test paths, or its name stopped matching."""
    if not is_test_path(new) or (is_test_name(old) and not is_test_name(new)):
        return False
    a, b = (p.lower().rpartition(".")[2].replace("yaml", "yml") for p in (old, new))
    if a != b and not (a in JS_EXTENSIONS and b in JS_EXTENSIONS):
        return False
    groups = [group for group in TEST_NAME_GROUPS if any(match_glob(old, g) for g in group)]
    # pytest does not collect tests.py by default, but Django does, so only the way into that name is suspect.
    if match_glob(new, "**/tests.py") and not match_glob(old, "**/tests.py"):
        return False
    # FooTest.java runs only from the test tree. The other names run wherever they are.
    if TEST_CASED_GLOBS in groups and in_test_dir(old) and not in_test_dir(new):
        return False
    return not groups or any(match_glob(new, g) for group in groups for g in group)


def is_code(text, path):
    """False for a blank or commented-out line. shortcut: block comments and skip markers count as code; the AI sees them."""
    text, ext = text.strip(), path.rpartition(".")[2].lower()
    if text.startswith("#") and (ext in HASH_IS_CODE or (ext == "php" and text.startswith("#["))):
        return True
    return bool(text) and not text.startswith(COMMENT_STARTS)


def classify(changes, added_lines, policy, deleted=None, deleted_code=None, undone=(), aliases=None):
    """changes: [(status, path)], added_lines: [(path, lineno, text)], deleted: {path: deleted line count}.

    deleted_code is deleted without blank and commented-out lines (default: the same counts).
    undone: like changes, for paths that differ from the base in some commit of the PR, but not in its head.
    aliases: {path: [other names]} from link_aliases, for the path rules only.
    """
    deleted, aliases = deleted or {}, aliases or {}
    deleted_code = deleted if deleted_code is None else deleted_code
    floors = []  # (risk, reason)
    # The diff hides these. If the default branch moves to a commit of this PR, what is undone here is undone there.
    for status, path in undone:
        risks = [rule["risk"] for rule in policy["path_rules"] if rule_hit(rule, path, aliases)]
        risks += ["high"] * (status in ("G", "O")) + [policy["deleted_test_risk"]] * is_test_path(path)
        if risks:
            floors.append((max(risks, key=LEVELS.index), f"changed and undone inside the PR: {path}"))
    paths = [p for s, p in changes if s not in ("X", "O")]
    covered = set()
    for path in dict.fromkeys(p for p in paths if HIDDEN.search(p)):
        floors.append(("high", f"hidden Unicode control character in the name of {path!a}"))
    for rule in policy["path_rules"]:
        hits = [p for p in paths if rule_hit(rule, p, aliases)]
        covered.update(hits)
        if hits:
            more = f" (+{len(hits) - 1} more)" if len(hits) > 1 else ""
            floors.append((rule["risk"], f"{rule['reason']}: {hits[0]}{more}"))

    # A submodule pointer bump pulls in code the diff does not show: a supply-chain change.
    for path in (p for s, p in changes if s == "G"):
        floors.append(("high", f"submodule pointer changed: {path}"))
    for path in (p for s, p in changes if s == "X"):
        floors.append(("medium", f"text or binary file under a name of another type: {path}"))
    for path in (p for s, p in changes if s == "O"):
        floors.append(("high", f"symlink that leaves the repository: {path}"))
    # "d": a test renamed to a non-test path. "T": a test replaced by a symlink or submodule. Neither runs any more.
    for path in (p for s, p in changes if s in ("D", "d", "T") and is_test_path(p)):
        floors.append((policy["deleted_test_risk"], f"deleted test file: {path}"))
    # A test gutted in place (or while renamed) is as good as deleted. Blank or commented lines do not make up for it.
    # Both counts: a line that looks like a comment can switch a test on, like "// Output:" in a Go example.
    for path in dict.fromkeys(p for s, p in changes if s in ("M", "R") and is_test_path(p)):
        added = [a[2] for a in added_lines if a[0] == path]
        if deleted.get(path, 0) > len(added) or deleted_code.get(path, 0) > sum(is_code(a, path) for a in added):
            floors.append((policy["deleted_test_risk"], f"test file shrunk: {path}"))

    # A rename is one changed file: its source ("r"/"d") counts for path rules, not for size.
    files = len({p for s, p in changes if s not in ("r", "d", "G", "X", "O")})
    # A bare carriage return also ends a line in Python and JavaScript, but not for git.
    lines = sum(1 + (0 if extension(path) in BINARY_EXTENSIONS else text.replace("\0", "").rstrip("\r").count("\r"))
                for path, _, text in added_lines) + sum(deleted.values())
    for n, unit in ((lines, "lines"), (files, "files")):
        for level in ("high", "medium"):
            limit = policy["size"][f"{level}_{unit}"]
            if n > limit:
                floors.append((level, f"{n} {unit} changed (over {limit})"))
                break

    patterns = [re.compile(rule["regex"]) for rule in policy["secret_patterns"]]
    for path, lineno, text in added_lines:
        plain = text.replace("\0", "")  # UTF-16
        if any(pattern.search(plain) for pattern in patterns):
            # Keep the report useful without including policy values or matched text.
            floors.append(("high", f"possible secret in {path}:{lineno}"))
        if LFS_OID.fullmatch(text):
            # As with a submodule, the new content is not in the diff.
            floors.append(("high", f"Git LFS pointer changed: {path}"))
        # An image or an archive holds any of these by chance. Under a name that runs, it would be rated as renamed.
        if extension(path) in BINARY_EXTENSIONS:
            continue
        # U+0085 is only two bytes, so other encodings hold it too. YAML, where it matters, refuses a file that is not UTF-8.
        seen = text.replace("\u0085", "") if NOT_UTF8.search(text) else text
        # A bare carriage return ends a line, and a comment, in Python and JavaScript. Git and most viewers show one line.
        # Prose may hold one, unless a tool reads it: pip ends a line of requirements.txt at each of these characters, and it
        # reads UTF-16 (the NUL), where others do not show. At the edge of a line they hide nothing: a page break.
        prose = extension(path) in PROSE_EXTENSIONS or path.rpartition("/")[2].lower() in PASSIVE_NAMES
        if path in covered and (prose or extension(path) == "in"):
            line_end = re.search("[\0\r\v\f\x1c-\x1e\x85\udc85]", text.rstrip("\r").strip("\v\f"))
        else:
            line_end = not prose and "\r" in plain.rstrip("\r")
        if HIDDEN.search(seen) or line_end:
            floors.append(("high", f"hidden Unicode control character in {path}:{lineno}"))

    # LEVELS.index raises on an unknown risk value in the policy: fail closed.
    risk = LEVELS[max([LEVELS.index(r) for r, _ in floors], default=0)]
    return {"risk": risk, "reasons": [reason for _, reason in floors], "files": files, "lines": lines}


def parse_name_status(out):
    """Parse `git diff --raw -M -z` (or `--name-status -M -z`) output into [(status, path)].

    A rename's source path is ("r", old), or ("d", old) when a test may no longer run under its new name.
    A text or binary file whose new name is that of code or of a page adds ("X", new path) after its change.
    A raw record whose old or new mode is 160000 (a submodule commit pointer) adds ("G", path) after its change.
    """
    tok = out.split("\0")
    if tok and tok[-1] == "":
        tok.pop()
    changes, i = [], 0
    while i < len(tok):
        meta = tok[i].split()
        gitlink = tok[i].startswith(":") and "160000" in (m.lstrip(":") for m in meta[:2])
        status = meta[-1][:1] if meta else ""
        if status in ("R", "C"):
            old, new = tok[i + 1], tok[i + 2]
            i += 3
            if status == "R":
                gone = is_test_path(old) and not still_a_test(old, new)
                changes.append(("d" if gone else "r", old))
            changes.append((status, new))
            if gains_a_type(old, new):
                changes.append(("X", new))
        elif status in ("A", "D", "M", "T"):
            changes.append((status, tok[i + 1]))
            i += 2
        else:
            raise ValueError(f"unexpected name-status record {tok[i]!r}")
        if gitlink:
            changes.append(("G", next(p for s, p in reversed(changes) if s != "X")))
    return changes


ESCAPES = {"a": 7, "b": 8, "t": 9, "n": 10, "v": 11, "f": 12, "r": 13, '"': 34, "\\": 92}


def unquote_git(s):
    """Decode a git C-style quoted path; a string not wrapped in double quotes is returned as is."""
    if len(s) < 2 or s[0] != '"' or s[-1] != '"':
        return s

    def byte(m):
        e = m[1].decode("latin-1")
        return bytes([int(e, 8) if len(e) == 3 else ESCAPES[e]])  # unknown escape raises: fail closed

    # Octal escapes are UTF-8 bytes, so decode on bytes, then the same way git_diff decodes stdout.
    raw = re.sub(rb"\\([0-7]{3}|.)", byte, s[1:-1].encode("utf-8", "surrogateescape"), flags=re.DOTALL)
    return raw.decode("utf-8", "surrogateescape")


def parse_patch(out):
    """Parse `git diff -U0` output into ([(path, lineno, text)], {path: deleted_count}, {path: deleted_code_count}).

    Lines of a deleted file are counted under "/dev/null" (its "+++" path). The last dict leaves out what is_code rejects.
    """
    added, deleted, deleted_code = [], {}, {}
    path, lineno, old, new = None, 0, 0, 0
    for line in out.split("\n"):
        if old or new:
            # Inside a hunk, counted by the header, so "+++ x" content is never read as a file header.
            if line.startswith("+") and new:
                added.append((path, lineno, line[1:]))
                lineno += 1
                new -= 1
            elif line.startswith("-") and old:
                deleted[path] = deleted.get(path, 0) + 1
                deleted_code[path] = deleted_code.get(path, 0) + is_code(line[1:], path)
                old -= 1
            elif not line.startswith("\\"):
                raise ValueError("unexpected line inside diff hunk")
        elif line.startswith("+++ "):
            # git quotes a path holding a double quote, backslash or control character, whatever core.quotePath says.
            path = unquote_git(line[4:].rstrip("\t"))
            path = path.removeprefix("b/")
        else:
            m = HUNK.match(line)
            if m:
                old = 1 if m[1] is None else int(m[1])
                lineno = int(m[2])
                new = 1 if m[3] is None else int(m[3])
    if old or new:
        raise ValueError("truncated diff hunk")
    return added, deleted, deleted_code


def undone_paths(base, head, changes):
    """[(status, path)] that differ from the merge base in some commit of the PR, but that are not in changes.

    A symlink gives ("O", path) too: it may have led anywhere. Only commits that descend from the merge base count: the default branch can be moved to no other commit of the PR.
    """
    def git(*args, stdin=b""):
        return subprocess.run(["git", *args], input=stdin, capture_output=True, check=True).stdout

    start = git("merge-base", base, head).split()[0]
    commits = git("rev-list", "--ancestry-path", f"{start.decode()}..{head}", "--").split()
    # "<commit> <start>" compares the two trees, whatever the commit's real parents are.
    out = git("diff-tree", "--stdin", "--no-commit-id", "-r", "-z", "--raw", "--no-renames", "--ignore-submodules=none",
              stdin=b"".join(c + b" " + start + b"\n" for c in commits))
    raw = out.decode("utf-8", "surrogateescape")
    tok = raw.split("\0")
    links = [("O", path) for meta, path in zip(tok[::2], tok[1::2], strict=False) if meta.split()[1] == "120000"]
    paths = {p for _, p in changes}
    return sorted({c for c in [*parse_name_status(raw), *links] if c[1] not in paths})


def link_aliases(head, paths):
    """-> ({path: [names]}, [("X" or "O", link)]) for the symlinks in head.

    The names a changed path also has: with .claude -> agent, agent/x is .claude/x. A changed link has the name of each file
    it brings in. In the list, for classify: the changed links that give a text or binary file the name of another
    type ("X"), and those out of the repository ("O"): the target may lead back in, and what it holds is unknown.

    shortcut: one link deep; follow chains if a repo protects a name through two links.
    """
    def git(*args, stdin=b""):
        return subprocess.run(["git", *args], input=stdin, capture_output=True, check=True).stdout

    tree = [entry.split(b"\t", 1) for entry in git("ls-tree", "-r", "-z", "--full-tree", head).split(b"\0")[:-1]]
    links = [(meta.split()[2], name.decode("utf-8", "surrogateescape")) for meta, name in tree if meta.startswith(b"120000 ")]
    blobs = io.BytesIO(git("cat-file", "--batch", stdin=b"".join(sha + b"\n" for sha, _ in links)) if links else b"")
    names, marks, aliases = {}, [], {}
    for _, link in links:
        target = blobs.read(int(blobs.readline().split()[2])).decode("utf-8", "surrogateescape")
        blobs.readline()
        target = posixpath.normpath(posixpath.join(posixpath.dirname(link), target))
        names.setdefault(target, []).append(link)
        if link in paths:
            raw = target.encode("utf-8", "surrogateescape")
            prefix = b"" if target == "." else raw + b"/"
            aliases[link] = [f"{link}/" + name[len(prefix):].decode("utf-8", "surrogateescape")
                             for _, name in tree if name.startswith(prefix)]
            if target == ".." or target.startswith(("../", "/")):
                marks.append(("O", link))
            elif gains_a_type(target, link) and not aliases[link]:  # not a directory; the target may come in a later PR
                marks.append(("X", link))
    for path in paths if names else ():
        # Every directory above the path, and the path itself. A target outside the repository matches none.
        cuts = [i for i, c in enumerate(path) if c == "/"] + [len(path)]
        found = [link + path[i:] for i in cuts for link in names.get(path[:i], ())]
        found += [f"{link}/{path}" for link in names.get(".", ())]
        if found:
            aliases[path] = aliases.get(path, []) + found
    return aliases, marks


def git_diff(*args):
    # --text: a PR-supplied .gitattributes `-diff` must not hide lines from the scan.
    # --ignore-submodules=none: a PR-supplied .gitmodules `ignore = all` must not hide a submodule pointer change.
    cmd = ["git", "-c", "core.quotePath=false", "diff", "--no-ext-diff", "--no-textconv", "--text",
           "--ignore-submodules=none", *args, "--"]
    r = subprocess.run(cmd, capture_output=True, check=False)
    if r.returncode != 0:
        raise RuntimeError(f"git diff failed: {r.stderr.decode('utf-8', 'replace').strip()}")
    # surrogateescape, not replace: paths differing only by invalid UTF-8 bytes must stay distinct.
    return r.stdout.decode("utf-8", "surrogateescape")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--policy", required=True)
    ap.add_argument("--base", required=True)
    ap.add_argument("--head", required=True)
    a = ap.parse_args()
    try:
        if a.base.startswith("-") or a.head.startswith("-"):
            raise ValueError("base and head must be revisions, not options")
        with open(a.policy, encoding="utf-8") as f:
            policy = json.load(f)
        rng = f"{a.base}...{a.head}"
        changes = parse_name_status(git_diff("--raw", "-M", "-z", rng))
        added, deleted, deleted_code = parse_patch(git_diff("-U0", "-M", rng))
        undone = undone_paths(a.base, a.head, changes)
        aliases, marks = link_aliases(a.head, {p for _, p in [*changes, *undone]})
        changed = {p for _, p in changes}
        result = classify([*changes, *(m for m in marks if m[1] in changed)], added, policy, deleted, deleted_code, undone, aliases)
    # Fail closed: any git, policy or parse error fails the gate with one stderr line and exit 1.
    # A policy file of the wrong shape can raise almost anything, so the catch stays broad.
    except Exception as error:  # noqa: BLE001
        print(f"risk.py: unable to rate the diff ({type(error).__name__})", file=sys.stderr)
        return 1
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
