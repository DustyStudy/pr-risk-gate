#!/usr/bin/env bash
# AI rating: one schema-checked Claude call with no built-in tools over the PR diff. Prints one JSON line: {"risk","verdict","reason"}.
# Fails closed: every failure path prints risk "high", verdict "CHANGES" and exits 0 (SPEC security rule 3).
set -euo pipefail

here="$(dirname "$0")"
model="${RISK_MODEL:-claude-sonnet-5-5}"
effort="${RISK_EFFORT:-medium}"
budget="${RISK_BUDGET:-0.25}"
# Seconds for the CLI call; well inside the workflow job's 15-minute limit, so a hung CLI still fails closed here.
limit="${RISK_TIMEOUT:-300}"

# Callers pass fixed text only, never model output, so printf is safe here.
fallback() {
  printf '{"risk":"high","verdict":"CHANGES","reason":"%s"}\n' "$1"
  exit 0
}

diff_file="${DIFF_FILE:-}"
[ -f "$diff_file" ] || fallback "AI rating unavailable: no diff file"
# Bytes, not characters: bytes >= characters, so the cap can only be stricter.
[ "$(wc -c < "$diff_file")" -le 60000 ] || fallback "diff too large to rate"
[ -n "${ANTHROPIC_API_KEY:-}" ] || fallback "AI rating disabled (no key)"

# Read first: a failed $(cat) inside the claude arguments would not stop the call, only empty the prompt.
prompt="$(cat "$here/../prompts/risk.md" 2>/dev/null)" || fallback "AI rating unavailable: no prompt"
[[ "$prompt" =~ [^[:space:]] ]] || fallback "AI rating unavailable: no prompt"
# MAJOR (only a new major version is left for a person) exists only where the gate vouches for the bump.
verdicts='["PASS","CHANGES"]'
# Set by the gate (gate.py is-dependabot), never by the PR. Hashes and SHAs cannot be checked from a diff, so without
# this the model refuses most routine bumps.
if [ "${DEPENDABOT:-}" = "true" ]; then
  verdicts='["PASS","CHANGES","MAJOR"]'
  extra="$(cat "$here/../prompts/dependabot.md" 2>/dev/null)" || fallback "AI rating unavailable: no prompt"
  [[ "$extra" =~ [^[:space:]] ]] || fallback "AI rating unavailable: no prompt"
  prompt+=$'\n\n'"$extra"
# Set by the gate (hashes.py) when PyPI and npm publish every package hash the PR adds.
elif [ "${HASHES_VERIFIED:-}" = "true" ]; then
  verdicts='["PASS","CHANGES","MAJOR"]'
  extra="$(cat "$here/../prompts/hashes.md" 2>/dev/null)" || fallback "AI rating unavailable: no prompt"
  [[ "$extra" =~ [^[:space:]] ]] || fallback "AI rating unavailable: no prompt"
  prompt+=$'\n\n'"$extra"
fi

work="$(mktemp -d)" || fallback "AI rating unavailable: no temp dir"
# `|| true`: under `set -e` a failed cleanup would replace the exit status, and this script always exits 0.
trap 'rm -rf "$work" || true' EXIT

# A carriage return inside a line would let PR text start a line that does not look like part of the diff. CRLF ends stay.
# prompts/risk.md explains [CR]. The PR's own [CR] becomes [C R], so that it cannot pose as one.
LC_ALL=C sed -e 's/\r$/\n/' -e 's/\[CR\]/[C R]/g' -e 's/\r/[CR]/g' -e 's/\n$/\r/' "$diff_file" > "$work/pr.diff" || fallback "AI rating unavailable: no diff copy"
[ "$(wc -c < "$work/pr.diff")" -le 90000 ] || fallback "diff too large to rate"

# Strict: the CLI validates the reply against this schema, and the jq checks below repeat it.
schema='{"type":"object","properties":{"risk":{"type":"string","enum":["low","medium","high"]},"verdict":{"type":"string","enum":'"$verdicts"'},"reason":{"type":"string"}},"required":["risk","verdict","reason"],"additionalProperties":false}'

# No built-in tools (no file, shell or network access) and --bare, so the model cannot read the runner's files
# or environment. Its only tool is the CLI's StructuredOutput, which carries the schema-checked reply.
# --max-turns 4: a schema-checked reply took 3 turns in the probe, which leaves one for a schema retry.
rc=0
# -k 10: SIGKILL if the CLI ignores SIGTERM. timeout signals the whole process group, so children die too.
timeout -k 10 "$limit" env -u GH_TOKEN claude -p "$prompt" --bare \
  --model "$model" --effort "$effort" --tools "" \
  --max-turns 4 --max-budget-usd "$budget" \
  --output-format json --json-schema "$schema" < "$work/pr.diff" > "$work/out.json" || rc=$?
jq -c '{is_error, subtype, num_turns, total_cost_usd}' "$work/out.json" >&2 2>/dev/null || true
# Why the API refused the call (bad key, no credit). Only when nothing was billed: then the text is the API's, not the
# model's, so it cannot quote the diff. -c keeps it one quoted line. For the log; never read as a rating.
jq -c 'select(.is_error == true and .total_cost_usd == 0) | {api_error: (.result | tostring | .[0:300])}' "$work/out.json" >&2 2>/dev/null || true
# A nonzero exit is never trusted, even if it left output behind. 124: timeout stopped the CLI.
[ "$rc" -ne 124 ] || fallback "AI rating unavailable: CLI timed out after ${limit}s"
[ "$rc" -eq 0 ] || fallback "AI rating unavailable: CLI exit $rc"

# The rating is read only from .structured_output of exactly one clean success envelope.
# The free-text .result is never parsed, and malformed JSON is never repaired.
reply="$(jq -ces 'select(length == 1) | .[0] | select(type == "object" and .is_error == false and .subtype == "success") | .structured_output | select(type == "object")' "$work/out.json" 2>/dev/null)" \
  || fallback "AI rating unavailable: no valid reply"
# jq rebuilds the object, so only the three validated fields reach stdout, on one line. A model reason must not start
# like a fallback's: gate.py does not cache those, so a PR could be re-rated until it passed.
jq -ce --argjson verdicts "$verdicts" 'select(keys == ["reason", "risk", "verdict"] and (.risk | IN("low", "medium", "high")) and (.verdict | IN($verdicts[])) and (.reason | type == "string")) | {risk, verdict, reason: (.reason | sub("^AI rating"; "The AI rating"))}' <<<"$reply" \
  || fallback "AI rating unavailable: invalid rating"
