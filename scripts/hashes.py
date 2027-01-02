"""pr-risk-gate: are all package hashes a PR adds the ones PyPI and npm publish? Prints true or false. See SPEC.md rule 14.

The files come from the PR, so they are data: read from git objects, never installed. Anything not fully understood
is false, which leaves the AI with its ordinary prompt.
"""
import argparse
import json
import posixpath
import re
import subprocess
import sys
import urllib.error
import urllib.request
from urllib.parse import quote

NPM_LOCKS = ("package-lock.json", "npm-shrinkwrap.json")
NPM_REGISTRY = "https://registry.npmjs.org/"
MAX_LOOKUPS = 200  # one request per release; the workflow also stops the script after two minutes
NAME = r"[A-Za-z0-9](?:[A-Za-z0-9._-]*[A-Za-z0-9])?"
VERSION = r"[A-Za-z0-9][A-Za-z0-9.+!_-]*"
# On a line with single spaces. pip reads options from the first word that starts with "-", so no word of the marker may,
# and only this spelling of --hash is accepted. "$" is left out because pip expands ${VARIABLES}.
MARKER = r" ?; ?[^\s$-][^\s$]*(?: [^\s$-][^\s$]*)*"
PINNED = re.compile(rf"({NAME})(?:\[[A-Za-z0-9._,-]*\])?==({VERSION})(?:{MARKER})?((?: --hash=sha256:[0-9a-f]{{64}})+)", re.ASCII)
LINE_END = "(?:\r\n|[\n\r\v\f\x1c-\x1e\x85\u2028\u2029\udc85])"  # where str.splitlines, and so pip, ends a line; the last one under Latin-1
NPM_NAME = re.compile(r"(?:@[A-Za-z0-9._~-]+/)?[A-Za-z0-9_~-][A-Za-z0-9._~-]*", re.ASCII)


def may_hold_pip_hashes(text):
    """True if pip could find a hash option in this text. It takes any prefix of --hash, and joins lines on a backslash."""
    # pip decodes UTF-16 and UTF-32 by the byte order mark, and the line ends and quotes below would not show in the bytes.
    if text.startswith(("\udcff\udcfe", "\udcfe\udcff", "\0\0\udcfe\udcff")):
        return True
    # pip decodes a file by its coding comment, so the option could be spelled in a way that does not show here.
    if any(re.match(r"\s*#.*coding[:=](?!\s*utf-8\b)", line, re.IGNORECASE) for line in text.split("\n")[:2]):
        return True
    text = re.sub(rf"(?<!\\)\\+(?:{LINE_END}\\+)*{LINE_END}\\*", "", text.replace("\0", ""))
    # pip splits the options like a shell does, so quotes and backslashes may sit inside them.
    return re.search(r"""-["'\\]*-["'\\]*h|sha(?:256|384|512):""", text) is not None


class Unverifiable(Exception):
    """Something in the change cannot be checked against a registry."""


def requirement_lines(text):
    """The logical lines of a pip requirements file, joined and stripped of comments the way pip does it."""
    # pip honours a coding comment and splits on some non-ASCII characters, so such a file could read differently there.
    if not text.isascii() or any("coding" in line for line in text.split("\n")[:2]):
        raise Unverifiable("requirements file with an unusual encoding")
    lines, parts = [], []
    for line in text.splitlines():
        comment = re.match(r"\s*#", line)
        if line.endswith("\\") and not comment:
            parts.append(line.strip("\\"))
            continue
        # pip: a comment line ends a continuation.
        lines.append("".join([*parts, " " + line if comment else line]))
        parts = []
    if parts:
        lines.append("".join(parts))
    lines = [re.sub(r"(^|\s+)#.*$", "", line).strip() for line in lines]
    return {" ".join(line.split()) for line in lines if line}


def new_pypi(base, head):
    """{(name, version): {sha256, ...}} for each requirement line that head adds."""
    found = {}
    for line in requirement_lines(head) - requirement_lines(base):
        m = PINNED.fullmatch(line)
        if not m:
            raise Unverifiable("a new requirements line is not a pinned release with sha256 hashes")
        name = re.sub(r"[-_.]+", "-", m[1]).lower()
        found.setdefault((name, m[2]), set()).update(re.findall(r"sha256:([0-9a-f]{64})", m[3]))
    return found


def npm_bins(name, bins):
    """{(command, file), ...} of a package's bin field. A bare string names the command after the package."""
    if isinstance(bins, str):
        bins = {name.rpartition("/")[2]: bins}
    return {(command, posixpath.normpath(path)) for command, path in (bins or {}).items()}


def new_npm(base, head):
    """{(name, version): {integrity, (command, file), ...}} for each installed package that head adds or changes.

    npm links the commands from the lock file, not from the package, so a changed one runs another program.
    """
    # shortcut: lockfileVersion 3 only (npm 9 and later); older files also hold a second tree. Add it if a repo needs it.
    try:
        old, new = json.loads(base or "{}"), json.loads(head)
        if new["lockfileVersion"] != 3 or "dependencies" in new:
            raise Unverifiable("package lock is not lockfileVersion 3")
        found = {}
        for path, entry in new["packages"].items():
            if path == "" or old.get("packages", {}).get(path) == entry:
                continue
            name = path.rpartition("node_modules/")[2]
            # A workspace, a link, a bundled package and an alias have no hash of their own under their own name.
            if ("node_modules/" not in path or entry.get("name", name) != name or not NPM_NAME.fullmatch(name)
                    or entry.get("link") or entry.get("inBundle")):
                raise Unverifiable("a new package lock entry is not a plain registry package")
            if not entry["resolved"].startswith(NPM_REGISTRY) or not re.fullmatch(VERSION, entry["version"], re.ASCII):
                raise Unverifiable("a new package lock entry does not come from the npm registry")
            found.setdefault((name, entry["version"]), set()).update({entry["integrity"], *npm_bins(name, entry.get("bin"))})
        return found
    except (ValueError, LookupError, TypeError, AttributeError) as e:
        raise Unverifiable(f"package lock not understood: {type(e).__name__}") from e


def pypi_hashes(name, version, fetch):
    release = fetch(f"https://pypi.org/pypi/{quote(name, safe='')}/{quote(version, safe='')}/json")
    return {f["digests"]["sha256"] for f in release["urls"] if f["yanked"] is False}


def npm_hashes(name, version, fetch):
    release = fetch(f"{NPM_REGISTRY}{quote(name, safe='@')}/{quote(version, safe='')}")
    if (release["name"], release["version"]) != (name, version):
        raise Unverifiable("npm answered for another release")
    return {release["dist"]["integrity"], *npm_bins(name, release.get("bin"))}


def verified(files, fetch):
    """True only if files, a list of (path, base text, head text), adds at least one hash and every one is published.

    Raises Unverifiable, or whatever fetch raises, when that cannot be decided.
    """
    wanted = []
    for path, base, head in files:
        if path.rpartition("/")[2] in NPM_LOCKS:
            wanted += [(npm_hashes, k, v) for k, v in new_npm(base, head).items()]
        elif may_hold_pip_hashes(base) or may_hold_pip_hashes(head):
            wanted += [(pypi_hashes, k, v) for k, v in new_pypi(base, head).items()]
    if len(wanted) > MAX_LOOKUPS:
        raise Unverifiable("too many new releases to look up")
    return bool(wanted) and all(hashes <= lookup(*release, fetch) for lookup, release, hashes in wanted)


# ---- I/O ----

def fetch_json(url):
    with urllib.request.urlopen(url, timeout=10) as r:  # https only: both callers build the URL from a constant
        return json.load(r)


def changed_files(repo_dir, base, head):
    def git(*args):
        return subprocess.run(["git", "-C", repo_dir, *args], capture_output=True, check=True).stdout

    def show(sha, path):
        # ls-tree first, so a file that is missing on one side is told apart from a failure.
        # A byte that is not UTF-8 becomes a surrogate, which no check below accepts.
        return git("show", f"{sha}:{path}").decode(errors="surrogateescape") if git("ls-tree", "-z", sha, "--", f":(literal){path}") else ""

    names = git("diff", "--name-only", "-z", "--no-renames", "--no-ext-diff", "--ignore-submodules=all", base, head)
    for path in names.decode().split("\0")[:-1]:
        yield path, show(base, path), show(head, path)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo-dir", required=True)
    parser.add_argument("--base", required=True, help="merge base of the PR")
    parser.add_argument("--head", required=True)
    args = parser.parse_args(argv)
    try:
        result = verified(changed_files(args.repo_dir, args.base, args.head), fetch_json)
    # Unknown -> not verified, which gets the ordinary prompt. Only the error type: the rest can hold PR text.
    except (Unverifiable, OSError, subprocess.CalledProcessError, ValueError, LookupError, TypeError, AttributeError) as e:
        print(f"package hashes not verified: {e if isinstance(e, Unverifiable) else type(e).__name__}", file=sys.stderr)
        result = False
    print("true" if result else "false")
    return 0


if __name__ == "__main__":
    sys.exit(main())
