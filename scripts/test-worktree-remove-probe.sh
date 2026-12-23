#!/usr/bin/env bash
# Tests for agentic-delivery/scripts/_wt_probe.sh as used by clean_finished.sh, reclaim_disk.sh and _clean_union.sh: a read-only
# worktrees/ parent or admin entry skips the remove, leaves every file intact and prints the plain remove command; writable removes.
# Read-only is simulated with chmod on throwaway dirs under $WORK (skipped when running as root, where chmod does not bind).
set -uo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"; SC="$ROOT/.claude/skills/agentic-delivery/scripts"
WORK="$(mktemp -d "${TMPDIR:-/tmp}/dcr-test-wtprobe.XXXXXX")"
trap 'chmod -R u+w "$WORK" 2>/dev/null; rm -rf "$WORK"' EXIT
export GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL=/dev/null GIT_AUTHOR_NAME=t GIT_AUTHOR_EMAIL=t@example.com GIT_COMMITTER_NAME=t GIT_COMMITTER_EMAIL=t@example.com
export LC_ALL=C
unset GIT_DIR GIT_INDEX_FILE GIT_WORK_TREE
[ "$(id -u)" != 0 ] || { echo "SKIP running as root"; exit 0; }
pass=0 fail=0
ok() { if [ "$1" -eq 0 ]; then echo "PASS  $2"; pass=$((pass + 1)); else echo "FAIL  $2"; fail=$((fail + 1)); fi; }
R="$WORK/repo"; git init -q -b main "$R"; echo a >"$R/a"; echo b >"$R/b"; git -C "$R" add -A; git -C "$R" commit -qm base
mk() { git -C "$R" worktree add -q -b "${1// /-}" "$WORK/$1" 2>/dev/null; }
# scenario <name> <parent-writable 0|1> <entry-writable 0|1> <expect-removed 0|1>
scen() {
  local n=$1 p=$2 e=$3 want=$4 out wt="$WORK/$1" ad
  mk "$n"; ad=$(git -C "$wt" rev-parse --absolute-git-dir)
  [ "$e" = 1 ] || chmod a-w "$ad"; [ "$p" = 1 ] || chmod a-w "$R/.git/worktrees"
  out=$(bash -c '. "$1"; wt_removable "$2" && git -C "$3" worktree remove "$2"' _ "$SC/_wt_probe.sh" "$wt" "$R" 2>&1 </dev/null)
  chmod u+w "$R/.git/worktrees" "$ad" 2>/dev/null
  if [ "$want" = 1 ]; then [ ! -e "$wt" ]; ok $? "$n: writable removes"
  else [ -f "$wt/a" ] && [ -f "$wt/b" ] && [ -f "$wt/.git" ] && [[ "$out" == *"git worktree remove "* ]] && [[ "$out" != *--force* ]]; ok $? "$n: skipped, files intact, plain command printed"; fi
}
scen ro-parent 0 1 0
scen ro-entry 1 0 0
scen ro-both 0 0 0
scen rw 1 1 1
scen "sp ace" 1 1 1
scen "sp ro" 0 1 0
# the three scripts source the one helper (no copy)
n=$(grep -l "wt_removable" "$SC"/clean_finished.sh "$SC"/_clean_union.sh "$SC"/reclaim_disk.sh | wc -l | tr -d " "); [ "$n" = 3 ]; ok $? "three remove scripts call wt_removable"
! grep -n "wt_removable()" "$SC"/clean_finished.sh "$SC"/_clean_union.sh "$SC"/reclaim_disk.sh >/dev/null; ok $? "no per-script copy of the helper"
# reclaim_disk --apply end to end: old clean merged lane tree. Read-only parent keeps it whole; writable parent (control) removes it.
rd() { RECLAIM_MIN_AGE_HOURS=1 bash -c 'cd "$1" && bash "$2" --apply' _ "$R" "$SC/reclaim_disk.sh" >"$WORK/rd.out" 2>"$WORK/rd.err" </dev/null; }
GIT_COMMITTER_DATE=2020-01-01T00:00:00Z mk old
chmod a-w "$R/.git/worktrees"; rd; chmod u+w "$R/.git/worktrees"
[ -f "$WORK/old/a" ] && [ -f "$WORK/old/b" ] && grep -q "git worktree remove" "$WORK/rd.err"; ok $? "reclaim_disk --apply: tree intact, command printed under read-only parent"
rd; [ ! -e "$WORK/old" ]; ok $? "reclaim_disk --apply: control removes the same tree when writable"
echo "$pass passed, $fail failed"; [ "$fail" = 0 ]
