#!/usr/bin/env bash
# run-ci-tests.sh switches the guard fire log off for every test it starts. Offline fixture.
set -uo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
W="$(mktemp -d "${TMPDIR:-/tmp}/dcr-rail-off.XXXXXX")" || exit 1; trap 'rm -rf "$W"' EXIT
R="$W/repo"; mkdir -p "$R/scripts/ci-tests.d" "$R/.claude/skills/agentic-delivery/scripts"
cp "$ROOT/scripts/run-ci-tests.sh" "$R/scripts/"
cp "$ROOT/.claude/skills/agentic-delivery/scripts/scrub_env.sh" "$R/.claude/skills/agentic-delivery/scripts/"
printf '[ "${PERUN_RAIL_LOG:-}" = off ]\n' >"$R/scripts/ci-tests.d/a.sh"
: >"$R/.claude/skills/agentic-delivery/scripts/lkg.py"
echo "exit 0" >"$R/scripts/ci-gates.sh"; echo "# none" >"$R/.banlist.txt"  # stub privacy gate; the runner fails closed without one
if (cd "$R" && unset PERUN_RAIL_LOG && bash scripts/run-ci-tests.sh >/dev/null 2>&1); then echo "Tests: 1/1"; else echo "FAIL  a test started by the runner can write the fire log"; exit 1; fi
