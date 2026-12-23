#!/usr/bin/env bash
# bench-size gate: passes at baseline, fails on +1 tracked file and on +1 byte, passes again on -1 file,
# passes when a dated acknowledgement row raises the ceiling, fails closed on a malformed row, and the
# real repo is within its recorded baseline; the README restore commands for removed raw output work. Fixture repo lives under $TMPDIR and is removed on exit.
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

# the shipped config speaks for a new raw-output folder anywhere under docs/, not only under docs/bench.
# The count comes from the highest docs row, so the acknowledgement row the gate asks for does not break this case.
over_docs() { # <config> <label>
  local n="$W/n.$2" top i
  mkdir -p "$n/docs/bench" "$n/docs/new-run/outputs"; git -C "$n" init -q; printf x >"$n/docs/bench/a"
  top="$(awk -F'\t' '$1=="docs" && $2+0>m{m=$2+0} END{print m+0}' "$1")"
  for ((i = 0; i < top; i++)); do echo "$n/docs/new-run/outputs/$i"; done | xargs touch
  git -C "$n" add -A
  rc=0; bash "$G" bench-size --config "$1" "$n" >"$W/log" 2>&1 || rc=$?; ok "$rc" 1 "a large new raw-output folder under docs/ fails the $2 config"
  grep -q "BENCH SIZE FAIL: docs has $((top + 1)) files" "$W/log" || { echo "FAIL - docs row message ($2)"; fail=1; }
}
over_docs scripts/bench-budget.tsv shipped
{ cat scripts/bench-budget.tsv; printf 'docs\t7400\t58000000\t2026-12-30\tack\n'; } >"$W/raised.tsv"
over_docs "$W/raised.tsv" raised

# the restore command in each README of a removed raw-output folder works in the shallow clone the top README
# recommends, brings the files back and changes no tracked file
S=docs/notes/security-seeded-1023
READMES="docs/idea-critic-calibration-1019/README.md $S/README.md docs/bench/token-voice-1026/README.md"
RAW="docs/idea-critic-calibration-1019/dev/outputs/a $S/out/a $S/raw/a $S/runs/tuned/out/a $S/runs/tuned/raw/a docs/bench/token-voice-1026/runs.jsonl"
g() { git -C "$W/s" -c user.name=t -c user.email=t@example.com "$@"; }
mkdir -p "$W/s"; g init -q
for f in $RAW $READMES; do mkdir -p "$W/s/$(dirname "$f")"; echo old >"$W/s/$f"; done
g add -A; g commit -qm old; g tag v1.698.0
(cd "$W/s" && rm -f $RAW); for f in $READMES; do cp "$f" "$W/s/$f"; done
mkdir -p "$W/s/$S/runs/later"; echo new >"$W/s/$S/runs/later/score.json"; g add -A; g commit -qm removed
git clone -q --depth 1 --no-tags "file://$W/s" "$W/c"
rc=0
for f in $READMES; do
  cmds="$(grep '^Removed from this tree' "$f" | grep -o '`git [^`]*`' | tr -d '`')"
  # the fetch is written after the restore ("first run ..."), so run it first
  { grep '^git fetch' <<<"$cmds" || true; grep -v '^git fetch' <<<"$cmds"; } >"$W/cmds"
  (cd "$W/c" && bash -e "$W/cmds") >>"$W/log" 2>&1 || rc=1
done
for f in $RAW; do [ -f "$W/c/$f" ] || rc=1; done
[ -z "$(git -C "$W/c" status --porcelain --untracked-files=no)" ] || rc=1
ok "$rc" 0 "README restore commands work in a shallow clone and touch no tracked file"

# what the security bench README says happens without the removed files is what happens
if [ ! -d "$S/runs/heldout2/out" ]; then
  rc=0; PYTHONDONTWRITEBYTECODE=1 python3 "$S/run.py" score heldout2 >"$W/log" 2>&1 || rc=$?; ok "$rc" 2 "scoring without the removed files exits 2"
  rc=0; grep -q 'missing arm dir' "$W/log" && grep '^Removed from this tree' "$S/README.md" | grep -q 'missing arm dir.*exit 2' || rc=$?; ok "$rc" 0 "the README names that error"
fi

# the real repo: under CI the base must be set (an empty BENCH_SIZE_BASE would silently skip the ratchet)
if [ -n "${CI:-}${GITHUB_ACTIONS:-}" ] && [ -z "${BENCH_SIZE_BASE:-}" ]; then echo "FAIL - BENCH_SIZE_BASE is empty under CI"; fail=1; fi
rc=0; bash "$G" bench-size ${BENCH_SIZE_BASE:+--base "$BENCH_SIZE_BASE"} --config scripts/bench-budget.tsv . >/dev/null 2>&1 || rc=$?; ok "$rc" 0 "real repo is within the recorded baseline (and, in CI, not above the base ref)"
exit "$fail"
