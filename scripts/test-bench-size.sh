#!/usr/bin/env bash
# bench-size gate: passes at baseline, fails on +1 tracked file and on +1 byte, passes again on -1 file,
# passes when a dated acknowledgement row raises the ceiling, fails closed on a malformed row, and the
# real repo is within its recorded baseline. Fixture repo lives under $TMPDIR and is removed on exit.
set -euo pipefail
cd "$(dirname "$0")/.."
G="$PWD/scripts/ci-gates.sh"
W="$(mktemp -d "${TMPDIR:-/tmp}/bench-size.XXXXXX")"
trap 'rm -rf "$W"' EXIT
fail=0
ok() { if [ "$1" = "$2" ]; then echo "PASS - $3"; else echo "FAIL - $3 (rc $1, want $2)"; fail=1; fi; }
run() { bash "$G" bench-size --config "$W/cfg.tsv" "$W/r" >"$W/log" 2>&1 && return 0 || return $?; }

mkdir -p "$W/r/docs/bench"
git -C "$W/r" init -q
printf 'aaaa' >"$W/r/docs/bench/a.txt"; printf 'bb' >"$W/r/docs/bench/b.txt"
git -C "$W/r" add -A
printf 'docs/bench\t2\t6\t2026-12-14\tbaseline\n' >"$W/cfg.tsv"

rc=0; run || rc=$?; ok "$rc" 0 "passes at baseline"

printf 'c' >"$W/r/docs/bench/c.txt"; git -C "$W/r" add -A
rc=0; run || rc=$?; ok "$rc" 1 "fails on +1 file"
grep -q 'BENCH SIZE FAIL: docs/bench has 3 files' "$W/log" || { echo "FAIL - message"; fail=1; }

git -C "$W/r" rm -qf docs/bench/c.txt
rc=0; run || rc=$?; ok "$rc" 0 "passes after the extra file is removed"

printf 'bbb' >"$W/r/docs/bench/b.txt"; git -C "$W/r" add -A
rc=0; run || rc=$?; ok "$rc" 1 "fails on +1 byte"

printf 'docs/bench\t2\t7\t2026-12-15\tack: one more byte\n' >>"$W/cfg.tsv"
rc=0; run || rc=$?; ok "$rc" 0 "passes with a dated acknowledgement row"

git -C "$W/r" rm -qf docs/bench/a.txt
rc=0; run || rc=$?; ok "$rc" 0 "passes on -1 file"

printf 'docs/bench\t9\t9\tsoon\tno real date\n' >"$W/cfg.tsv"
rc=0; run || rc=$?; ok "$rc" 1 "fails closed on an undated row"

rc=0; bash "$G" bench-size --config "$W/none.tsv" "$W/r" >/dev/null 2>&1 || rc=$?; ok "$rc" 1 "fails closed on a missing config"

rc=0; bash "$G" bench-size --config scripts/bench-budget.tsv . >/dev/null 2>&1 || rc=$?; ok "$rc" 0 "real repo is within the recorded baseline"
exit "$fail"
