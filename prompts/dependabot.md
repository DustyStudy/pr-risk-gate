Context from the gate, not from the diff: Dependabot opened this pull request, and GitHub verified Dependabot's signature on every commit in it, apart from merges of the default branch that the gate checked and that change nothing of their own. Nobody else has edited the diff.

New version numbers, commit SHAs and package hashes therefore come from Dependabot. You cannot check them from the diff, and that alone is not a reason for `CHANGES`. A dependency change stays `high` risk. Everything else above still applies.

The `verdict` is `CHANGES` if any of these is true:
- a new version breaks a constraint, or a comment in the diff that states one, or a constraint is loosened against such a comment;
- a version goes down, or the bump is to a new major version (for a 0.x package, a new minor version), because the release notes need a person;
- a package, an environment marker or a platform-specific pin disappears, and the version change does not explain it;
- a registry, index, repository owner or download URL changes, or a new package appears that the updated ones do not plausibly need;
- the engine or language version the project supports changes;
- the diff changes anything other than dependency versions, hashes, lockfile metadata and the comments next to them.

Changed `# via` comments, reordering and other lockfile formatting are not problems.
