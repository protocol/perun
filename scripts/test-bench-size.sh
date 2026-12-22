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

printf 'docs/bench\t2\t7\t2026-12-15\tack\n' >"$W/cfg.tsv"
printf 'restored raw run' >"$W/r/docs/bench/untracked.txt"
rc=0; run || rc=$?; ok "$rc" 0 "untracked files (scripts/fetch-bench.sh) do not count"
rm -f "$W/r/docs/bench/untracked.txt"

printf 'docs/bench\t9\t9\tsoon\tno real date\n' >"$W/cfg.tsv"
rc=0; run || rc=$?; ok "$rc" 1 "fails closed on an undated row"

rc=0; bash "$G" bench-size --config "$W/none.tsv" "$W/r" >/dev/null 2>&1 || rc=$?; ok "$rc" 1 "fails closed on a missing config"

for bad in 'docs/bench\t\t6\t7\t2026-12-14\tn' 'docs/bench\t\t6\t2026-12-14\tn' 'docs/bench\t2\t\t2026-12-14\tn' 'docs/bench\tx\t6\t2026-12-14\tn' 'docs/bench\t2\t6x\t2026-12-14\tn'; do
  printf "$bad\n" >"$W/cfg.tsv"
  rc=0; run || rc=$?; ok "$rc" 1 "fails closed on a bad count field: $bad"
done

# an acknowledgement row below the baseline is rejected; equal to it passes
printf 'docs/bench\t2\t6\t2026-12-14\tbaseline\ndocs/bench\t2\t5\t2026-12-15\tack too low\n' >"$W/cfg.tsv"
rc=0; run || rc=$?; ok "$rc" 1 "fails on an acknowledgement row below the baseline"
printf 'docs/bench\t2\t6\t2026-12-14\tbaseline\ndocs/bench\t2\t6\t2026-12-15\tack equal\n' >"$W/cfg.tsv"
rc=0; run || rc=$?; ok "$rc" 0 "passes on an acknowledgement row equal to the baseline"

# the baseline row may not rise vs the base ref (fixture commit lives under $W, never the real repo)
printf 'docs/bench\t2\t6\t2026-12-14\tbaseline\n' >"$W/r/cfg.tsv"
git -C "$W/r" add -A
git -C "$W/r" -c user.name=t -c user.email=t@example.com commit -qm base
runb() { bash "$G" bench-size --base HEAD --config "$W/r/cfg.tsv" "$W/r" >"$W/log" 2>&1 && return 0 || return $?; }
rc=0; runb || rc=$?; ok "$rc" 0 "passes when the baseline row equals the base ref"
printf 'docs/bench\t3\t7\t2026-12-14\traised baseline\n' >"$W/r/cfg.tsv"
rc=0; runb || rc=$?; ok "$rc" 1 "fails when the baseline row rises vs the base ref"
grep -q 'baseline row for docs/bench rose' "$W/log" || { echo "FAIL - rise message"; fail=1; }
printf 'docs/bench\t2\t6\t2026-12-14\tbaseline\ndocs/bench\t3\t7\t2026-12-15\tack\n' >"$W/r/cfg.tsv"
rc=0; runb || rc=$?; ok "$rc" 0 "an acknowledgement row after an unchanged baseline passes"
rc=0; bash "$G" bench-size --base nosuchref --config "$W/r/cfg.tsv" "$W/r" >/dev/null 2>&1 || rc=$?; ok "$rc" 1 "fails closed on an unresolvable base ref"

rc=0; bash "$G" bench-size --base "" --config "$W/r/cfg.tsv" "$W/r" >/dev/null 2>&1 || rc=$?; ok "$rc" 1 "fails closed on an empty --base value"

# base resolves but the config is absent there: skip only when this change adds it (and say SKIP), else fail closed
printf 'docs/bench\t2\t6\t2026-12-14\tbaseline\n' >"$W/r/added.tsv"; git -C "$W/r" add added.tsv
rc=0; bash "$G" bench-size --base HEAD --config "$W/r/added.tsv" "$W/r" >"$W/log" 2>&1 || rc=$?; ok "$rc" 0 "a config added by this change skips the base ratchet"
grep -q 'SKIP base ratchet' "$W/log" || { echo "FAIL - SKIP notice"; fail=1; }
# base has the config under another path (moved dir): fail closed, never SKIP
mkdir -p "$W/r/sub"; printf 'docs/bench\t2\t6\t2026-12-14\tbaseline\n' >"$W/r/sub/cfg.tsv"; git -C "$W/r" add sub/cfg.tsv
rc=0; bash "$G" bench-size --base HEAD --config "$W/r/sub/cfg.tsv" "$W/r" >"$W/log" 2>&1 || rc=$?; ok "$rc" 1 "fails closed when the base has the config at another path"
grep -q 'at another path' "$W/log" || { echo "FAIL - moved-config message"; fail=1; }
# same, with a non-ASCII basename (base has it at the root, the change moves it under sub/)
printf 'docs/bench\t2\t6\t2026-12-14\tbaseline\n' >"$W/r/café.tsv"; git -C "$W/r" add café.tsv
git -C "$W/r" -c user.name=t -c user.email=t@example.com commit -qm nonascii
cp "$W/r/café.tsv" "$W/r/sub/café.tsv"; git -C "$W/r" rm -qf café.tsv; git -C "$W/r" add sub/café.tsv
rc=0; bash "$G" bench-size --base HEAD --config "$W/r/sub/café.tsv" "$W/r" >"$W/log" 2>&1 || rc=$?; ok "$rc" 1 "fails closed on a moved non-ASCII config basename"
grep -q 'at another path' "$W/log" || { echo "FAIL - non-ASCII moved-config message"; fail=1; }
printf 'docs/bench\t2\t6\t2026-12-14\tbaseline\n' >"$W/r/untracked.tsv"
rc=0; bash "$G" bench-size --base HEAD --config "$W/r/untracked.tsv" "$W/r" >/dev/null 2>&1 || rc=$?; ok "$rc" 1 "fails closed when the config is absent at base and untracked"
# a base row with an empty count is rejected, not skipped
printf 'docs/bench\t\t6\t7\t2026-12-14\tbad\n' >"$W/r/badbase.tsv"; git -C "$W/r" add badbase.tsv
git -C "$W/r" -c user.name=t -c user.email=t@example.com commit -qm badbase
printf 'docs/bench\t2\t6\t2026-12-14\tbaseline\n' >"$W/r/badbase.tsv"
rc=0; bash "$G" bench-size --base HEAD --config "$W/r/badbase.tsv" "$W/r" >/dev/null 2>&1 || rc=$?; ok "$rc" 1 "fails closed on a non-numeric base row"

# a failing ls-tree -r (a tree object missing from the base) fails closed with "cannot list", never SKIP
mkdir -p "$W/m/d"; git -C "$W/m" init -q; printf x >"$W/m/d/f"; printf x >"$W/m/g"; git -C "$W/m" add -A
git -C "$W/m" -c user.name=t -c user.email=t@example.com commit -qm m
tr="$(git -C "$W/m" rev-parse HEAD:d)"; rm -f "$W/m/.git/objects/${tr:0:2}/${tr:2}"
printf 'docs/bench\t2\t6\t2026-12-14\tbaseline\n' >"$W/m/cfg.tsv"
rc=0; bash "$G" bench-size --base HEAD --config "$W/m/cfg.tsv" "$W/m" >"$W/log" 2>&1 || rc=$?; ok "$rc" 1 "fails closed when ls-tree cannot list the base"
grep -q 'cannot list' "$W/log" || { echo "FAIL - cannot-list message"; fail=1; }

# the real repo: under CI the base must be set (an empty BENCH_SIZE_BASE would silently skip the ratchet)
if [ -n "${CI:-}${GITHUB_ACTIONS:-}" ] && [ -z "${BENCH_SIZE_BASE:-}" ]; then echo "FAIL - BENCH_SIZE_BASE is empty under CI"; fail=1; fi
rc=0; bash "$G" bench-size ${BENCH_SIZE_BASE:+--base "$BENCH_SIZE_BASE"} --config scripts/bench-budget.tsv . >/dev/null 2>&1 || rc=$?; ok "$rc" 0 "real repo is within the recorded baseline (and, in CI, not above the base ref)"
exit "$fail"
