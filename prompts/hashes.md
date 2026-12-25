Context from the gate, not from the diff: the gate looked up the hashes that this diff adds as `--hash=sha256:` in pip requirements files and as `integrity` in npm lock files (`package-lock.json`, `npm-shrinkwrap.json`). PyPI or npm publishes each one for exactly the package and version it is pinned to, and PyPI has not marked any of those files as withdrawn.

So being unable to check those hashes from the diff is not a reason for `CHANGES`. It shows that the hashes are genuine, not that a release is safe. Hashes in other files, commit SHAs and container digests were not checked. A dependency change stays `high` risk. Everything else above still applies.

For the dependency changes, the `verdict` is `CHANGES` if any of these is true:
- a new version breaks a constraint, or a comment in the diff that states one, or a constraint is loosened against such a comment;
- a version goes down;
- anything other than a package whose new hashes the gate looked up moves to a new major version: an action, a container image, a module, or a package in another lock file or pinned without a hash;
- a package, an environment marker or a platform-specific pin disappears, and the version change does not explain it;
- a registry, index, repository owner or download URL changes, or a new package appears that the updated ones do not plausibly need;
- the engine or language version the project supports changes.

This pull request can also get a third `verdict`, `MAJOR`. Use it when nothing above calls for `CHANGES` and a package whose new hashes the gate looked up moves to a new major version (for a 0.x package, a new minor version). It means that the only open point is the release notes, which a person must read before approving. Such a bump is never `PASS`. When `CHANGES` and `MAJOR` both fit, it is `CHANGES`. Name the package and both versions in `reason`. The JSON reply may then hold `"verdict":"MAJOR"`.

Changed `# via` comments, reordering and other lockfile formatting are not problems.
