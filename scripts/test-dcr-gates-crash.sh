#!/usr/bin/env bash
# #2558: a gate script that crashes (uncaught exception) exits 1, the same code as a finding. dcr-gates.sh must
# report it as "could not check", never as "<gate> FAIL", and still exit non-zero (fail closed). A real finding
# (exit 1, no traceback) keeps the FAIL wording.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
RUNNER="$ROOT/.claude/skills/deep-code-review/templates/dcr-gates.sh"
WORK="$(mktemp -d "${TMPDIR:-/tmp}/dcr-gates-crash-test.XXXXXX")"
trap 'rm -rf "$WORK"' EXIT
export GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL=/dev/null
fx="$WORK/repo"
mkdir -p "$fx/scripts" "$fx/.claude/skills/deep-code-review/scripts"
cp "$RUNNER" "$fx/scripts/dcr-gates.sh"
printf '# stub skill\n' >"$fx/.claude/skills/deep-code-review/SKILL.md"
for s in fix_class_gate derived_numbers parity_differ token_differ; do
  printf 'import sys\nsys.exit(0)\n' >"$fx/.claude/skills/deep-code-review/scripts/$s.py"
done
stub() { printf '%s\n' "import sys" "if '--selftest' in sys.argv: sys.exit(0)" "$1" >"$fx/.claude/skills/deep-code-review/scripts/binaries_gate.py"; }
run() { if bash "$fx/scripts/dcr-gates.sh" >"$WORK/out.txt" 2>&1; then RC=0; else RC=$?; fi; cat "$WORK/out.txt" >"$WORK/debug.txt"; }
fail=0
check() { if "$@"; then echo "PASS  $LABEL"; else echo "FAIL  $LABEL"; fail=1; fi; }

stub 'raise TypeError("zip() takes no keyword arguments")'
run
LABEL="crash: exits non-zero";                       check [ "$RC" -ne 0 ]
LABEL="crash: reported as could not check";          check grep -q 'binaries_gate COULD NOT CHECK' "$WORK/out.txt"
LABEL="crash: never labelled FAIL";                  check bash -c "! grep -q 'binaries_gate FAIL' '$WORK/out.txt'"

stub 'x = ('
run
LABEL="syntax error: could not check";              check grep -q 'binaries_gate COULD NOT CHECK' "$WORK/out.txt"
LABEL="syntax error: never labelled FAIL";          check bash -c "! grep -q 'binaries_gate FAIL' '$WORK/out.txt'"

stub 'print("finding: banned file"); sys.exit(1)'
run
LABEL="finding: exits non-zero";                     check [ "$RC" -ne 0 ]
LABEL="finding: keeps FAIL wording";                 check grep -q 'binaries_gate FAIL' "$WORK/out.txt"
LABEL="finding: not labelled could not check";       check bash -c "! grep -q 'COULD NOT CHECK' '$WORK/out.txt'"

stub 'sys.exit(0)'
sd="$fx/.claude/skills/deep-code-review/scripts/token_differ.py"
printf 'import sys\nif "--selftest" in sys.argv: raise KeyError("boom")\n' >"$sd"
run
LABEL="selftest crash: exits non-zero";             check [ "$RC" -ne 0 ]
LABEL="selftest crash: could not check";            check grep -q 'selftest COULD NOT CHECK.*token_differ' "$WORK/out.txt"
LABEL="selftest crash: not 'selftest FAILED'";      check bash -c "! grep -q 'selftest FAILED for .*token_differ' '$WORK/out.txt'"
printf 'import sys\nsys.exit(0)\n' >"$sd"
run
LABEL="clean: passes";                               check grep -q 'binaries_gate PASS' "$WORK/out.txt"
exit "$fail"
