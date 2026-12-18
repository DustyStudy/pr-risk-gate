#!/usr/bin/env bash
# The checks that define "done" for this repo. CI's required jobs and the Claude Stop hook run this.
#   bash scripts/check.sh          every part
#   bash scripts/check.sh lint     shellcheck, ruff, py_compile, no event interpolation in run blocks (job "Lint")
#   bash scripts/check.sh test     unit tests (job "Unit tests")
# Needs python3, git, jq, shellcheck, and ruff on PATH (Linux):
#   pip install --require-hashes --only-binary=:all: -r requirements-dev.txt
# Gitleaks, zizmor and Trivy stay in CI only.
# Prints output only for failing checks, so the hook's 60-line tail shows the failure.
set -uo pipefail
cd "$(dirname "$0")/.." || exit 1

failures=()

run() {
  local name=$1 out; shift
  if ! out=$("$@" 2>&1); then
    failures+=("$name")
    printf '== %s\n%s\n\n' "$name" "$out"
  fi
}

# Untrusted event text must reach a shell through env:, never by interpolation.
# shortcut: indentation-based scan of run: keys, not a YAML parser; zizmor's template-injection audit is the deeper check.
no_event_interpolation() {
  awk '
    { ind = match($0, /[^ ]/) - 1 }
    /^ *(- )?run:/ { key = ind + ($0 ~ /^ *- / ? 2 : 0); inrun = 1 }
    inrun && NF && ind <= key && $0 !~ /^ *(- )?run:/ { inrun = 0 }
    inrun && /[$][{][{].*github[.]event/ { print FILENAME ":" FNR ": " $0; bad = 1 }
    END { exit bad }
  ' .github/workflows/*.yml examples/*.yml
}

part_lint() {
  run "shellcheck" shellcheck --severity=style scripts/*.sh
  run "ruff" ruff check .
  run "py_compile" python3 -m py_compile scripts/*.py
  run "no event interpolation in run blocks" no_event_interpolation
}

part_test() {
  run "unit tests" python3 -m unittest discover -s tests
}

parts=("$@")
((${#parts[@]})) || parts=(lint test)
for part in "${parts[@]}"; do
  case $part in
    lint | test) "part_$part" ;;
    *) echo "unknown part: $part (use lint or test)" >&2; exit 2 ;;
  esac
done

if ((${#failures[@]})); then
  echo "FAILED (${#failures[@]}):"
  printf '  - %s\n' "${failures[@]}"
  exit 1
fi
echo "All checks passed."
