#!/usr/bin/env bash
# run-ci-tests.sh gives each test a soft process limit, so a test that keeps starting processes cannot use up the user's.
# This test first limits itself to 400 processes above the present number. A skipped limit check fails when CI=true.
set -uo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
now="$(ps -U "$(id -u)" $([ "$(uname -s)" != Linux ] || echo -L) -o pid= 2>/dev/null | wc -l | tr -d ' ')"
P=1500; [ "${now:-0}" -eq 0 ] || P=$((now + 400))
soft="$(ulimit -S -u)"; [ "$soft" = unlimited ] || [ "$soft" -gt "$P" ] || P="$soft"
ulimit -S -u "$P" || exit 1
W="$(mktemp -d "${TMPDIR:-/tmp}/dcr-test-nproc.XXXXXX")" && [ -n "$W" ] || exit 1
trap 'rm -rf "$W"' EXIT
mkdir -p "$W/r/scripts/ci-tests.d" "$W/r/.claude/skills/agentic-delivery/scripts" "$W/bin"
cp "$ROOT/scripts/run-ci-tests.sh" "$W/r/scripts/"
cp "$ROOT/.claude/skills/agentic-delivery/scripts/scrub_env.sh" "$W/r/.claude/skills/agentic-delivery/scripts/"
echo 'exit 0' >"$W/r/scripts/ci-gates.sh"; : >"$W/r/.banlist.txt"
printf '#!/bin/sh\n[ -n "${FAKE_N:-}" ] || exit 1\n[ -z "${GROW:-}" ] || { echo >>"$GROW"; FAKE_N=$((FAKE_N + $(wc -l <"$GROW"))); }\ni=0; while [ "$i" -lt "$FAKE_N" ]; do echo "$i"; i=$((i+1)); done\n' >"$W/bin/ps"
chmod +x "$W/bin/ps"
pass=0 n=0 fail=0
ok() { n=$((n+1)); if [ "$1" -eq 0 ]; then pass=$((pass+1)); echo "PASS  $2"; else fail=1; echo "FAIL  $2"; sed 's/^/      /' "$W/out" | tail -5; fi; }
run() { (cd "$W/r" && env "$@" bash scripts/run-ci-tests.sh) >"$W/out" 2>&1; }

echo "echo \"soft=\$(ulimit -S -u)\"" >"$W/r/scripts/ci-tests.d/a.sh"
cp "$W/r/scripts/ci-tests.d/a.sh" "$W/r/scripts/ci-tests.d/b.sh"
run PATH="$W/bin:$PATH" FAKE_N=
[ "$(grep -c 'without a process limit' "$W/out")" = 1 ] && [ "$(grep -cx "soft=$P" "$W/out")" = 2 ]; ok $? "unreadable process count: one line, limit unchanged"
e=800; [ "$P" -gt 1000 ] || e=$((P - 200))  # a small machine: keep the stand-in count above zero
run PATH="$W/bin:$PATH" FAKE_N=$((P - 100 - e)) PERUN_TEST_NPROC_EXTRA="$e"
[ "$(grep -cx "soft=$((P - 100))" "$W/out")" = 2 ]; ok $? "limit lowered to the count plus the extra"
run PATH="$W/bin:$PATH" FAKE_N="$P"
[ "$(grep -cx "soft=$P" "$W/out")" = 2 ]; ok $? "limit never raised"
run PATH="$W/bin:$PATH" FAKE_N=$((P - 100 - e)) PERUN_TEST_NPROC_EXTRA="$e" GROW="$W/grow"
grep -qx "soft=$((P - 99))" "$W/out" && grep -qx "soft=$((P - 98))" "$W/out"; ok $? "processes counted again before each test"
if [ "$(id -u)" -ne 0 ]; then  # root ignores the limit
  run PATH="$W/bin:$PATH" FAKE_N=1 PERUN_TEST_NPROC_EXTRA=1; rc=$?
  [ "$rc" -eq 0 ] && [ "$(grep -c 'without a process limit' "$W/out")" = 1 ] && [ "$(grep -cx "soft=$P" "$W/out")" = 2 ]
  ok $? "ps shows fewer processes than the kernel counts: the tests still run"
fi
echo 'exit 1' >"$W/r/scripts/ci-tests.d/a.sh"
run PATH="$W/bin:$PATH" FAKE_N=$((P - 100 - e)) PERUN_TEST_NPROC_EXTRA="$e"
[ "$(grep -c "(process limit $((P - 100)), PERUN_TEST_NPROC_EXTRA)" "$W/out")" = 2 ]; ok $? "a failure under a limit names it at once and again in the last lines"

# A stub that starts at most 120 short children and stops at the first failed start: under 60 spare processes it cannot get them all.
if [ "${now:-0}" -eq 0 ] || [ "$(id -u)" -eq 0 ]; then
  echo "SKIP  process limit reached: the process count is unreadable here, or root ignores the limit"
  [ "${CI:-}" != true ] || { n=$((n+1)); fail=1; }
else
  cat >"$W/r/scripts/stub.py" <<'STUB'
import subprocess
import sys

kids, code = [], 0
try:
    for _ in range(120):
        kids.append(subprocess.Popen(["sleep", "20"]))
except OSError:
    code = 1
finally:
    for kid in kids:
        kid.kill()
        kid.wait()
print(f"started={len(kids)}")
sys.exit(code)
STUB
  rm -f "$W/r/scripts/ci-tests.d/b.sh"
  echo 'python3 scripts/stub.py' >"$W/r/scripts/ci-tests.d/a.sh"
  run PERUN_TEST_NPROC_EXTRA=60; rc=$?
  started="$(sed -n 's/^started=//p' "$W/out")"
  echo "process limit: rc=$rc started=$started"
  [ "$rc" -ne 0 ] && [ -n "$started" ] && [ "$started" -lt 120 ] && grep -q 'FAIL scripts/ci-tests.d/a.sh' "$W/out"
  ok $? "a test past its process limit is reported as failed, and the runner still prints its result"
fi
echo "Tests: $pass/$n passed"
exit "$fail"
