#!/usr/bin/env bash
# Tests for train_land.sh's UI_DATA_GLOBS gate: a PR touching a data path that feeds rendered pages is refused (exit 7, nothing merged)
# when BROWSER_CMD is unset or skip, never takes the disjoint or one-PR fast path when BROWSER_CMD is set, and with UI_DATA_GLOBS unset
# behaves as before. Plain bash; gh is a PATH stub. Writes only under $WORK.
set -uo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SC="$ROOT/.claude/skills/agentic-delivery/scripts"
WORK="$(mktemp -d "${TMPDIR:-/tmp}/dcr-test-train-ui-data.XXXXXX")"
trap 'rm -rf "$WORK"' EXIT
export GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL=/dev/null PERUN_WAIT_LEDGER="$WORK/wait.jsonl"
pass=0 fail=0
ok() { if [ "$1" -eq 0 ]; then echo "PASS  $2"; pass=$((pass + 1)); else echo "FAIL  $2"; fail=$((fail + 1)); fi; }
g() { git -C "$R" -c user.email=t@example.com -c user.name=T "$@"; }

git init -q --bare "$WORK/origin.git" -b main
R="$WORK/clone"; git clone -q "$WORK/origin.git" "$R" 2>/dev/null
mkdir -p "$R/scripts" "$R/data"; echo old >"$R/data/old.json"; cp "$ROOT/scripts/land-release.sh" "$R/scripts/"; g add scripts data; g commit -q -m base; g push -q origin HEAD:main
B=$(g rev-parse HEAD)
g checkout -q -b pr1 "$B"; echo 1 >"$R/f1"; g add f1; g commit -q -m "pr 1"
g checkout -q --detach "$B"

STUB="$WORK/stub"; mkdir -p "$STUB/bin"
cat >"$STUB/bin/gh" <<'STUBEOF'
#!/usr/bin/env bash
echo "gh $*" >>"$STUB/calls.log"
n=$3
case "$1 $2" in
  "pr view") f=${5#.}; case $f in headRefName) echo "br$n";; headRefOid) echo "head$n";; baseRefName) echo main;; mergeable) echo MERGEABLE;; isDraft) echo false;; esac ;;
  "pr diff") [ ! -e "$STUB/fail.$n" ] || exit 1; cat "$STUB/files.$n" ;;
  "pr list") ;;
  "pr merge") echo "merged $n" ;;
esac
STUBEOF
chmod +x "$STUB/bin/gh"
export STUB PATH="$STUB/bin:$PATH"
cd "$R" || exit 2

run() { # run <files-of-1> [env...]: one PR; output in $out, exit code in $rc
  echo "$1" >"$STUB/files.1"; : >"$STUB/calls.log"; rm -f "$STUB/fail.1"
  out=$(env "${@:2}" VERIFY_CMD='echo RED; exit 1' UNION_DIRS="$R" LOG_DIR="$WORK" BACKFILL_FILE="$WORK/b.txt" WAIT_SECS=0 \
    bash "$SC/train_land.sh" t 1 2>&1); rc=$?
}
G='data/*.json'

run data/pages.json UI_DATA_GLOBS="$G" BROWSER_CMD=skip
[ $rc -eq 7 ] && grep -q "UI DATA: #1 touches data/pages.json" <<<"$out" && [ "$(grep -c "^UI DATA:" <<<"$out")" -eq 1 ] && ! grep -q "pr merge" "$STUB/calls.log"; ok $? "(a) data-only PR with BROWSER_CMD=skip is refused (exit 7) with exactly one UI DATA line, nothing merged"
run data/pages.json UI_DATA_GLOBS="$G"
[ $rc -eq 7 ] && grep -q "UI DATA" <<<"$out" && ! grep -q "pr merge" "$STUB/calls.log"; ok $? "(b) same with BROWSER_CMD unset"
run data/pages.json UI_DATA_GLOBS="$G" BROWSER_CMD='true'
grep -q "no GREEN union" <<<"$out" && ! grep -qE "no union proof|one-PR train" <<<"$out" && ! grep -q "UI DATA" <<<"$out" && ! grep -q "pr merge" "$STUB/calls.log"; ok $? "(c) same PR with BROWSER_CMD set goes to the union, no fast path"
run data/pages.json X=1
[ $rc -eq 0 ] && grep -q "one-PR train" <<<"$out" && grep -q "pr merge 1" "$STUB/calls.log"; ok $? "(d) UI_DATA_GLOBS unset: data-only PR still takes the one-PR fast path"
run data/new.json UI_DATA_GLOBS="$G" BROWSER_CMD=skip
[ $rc -eq 7 ] && grep -q "UI DATA: #1 touches data/new.json" <<<"$out" && ! grep -q "pr merge" "$STUB/calls.log"; ok $? "(e) a matching file already in the checkout does not hide a PR adding another (glob never pathname-expanded)"
echo data/pages.json >"$STUB/files.1"; : >"$STUB/calls.log"; : >"$STUB/fail.1"
out=$(UI_DATA_GLOBS="$G" BROWSER_CMD=skip VERIFY_CMD='echo RED; exit 1' UNION_DIRS="$R" LOG_DIR="$WORK" BACKFILL_FILE="$WORK/b.txt" WAIT_SECS=0 bash "$SC/train_land.sh" t 1 2>&1); rc=$?
[ $rc -eq 7 ] && grep -q "file list unavailable" <<<"$out" && ! grep -q "pr merge" "$STUB/calls.log"; ok $? "(f) unreadable file list fails closed: refused (exit 7), nothing merged"
rm -f "$WORK/paths.txt" "$STUB/fail.1"
echo data/pages.json >"$STUB/files.1"; : >"$STUB/calls.log"
out=$(UI_DATA_GLOBS="$G" BROWSER_CMD='printf %s "$UI_DATA_PATHS" >"'"$WORK"'/paths.txt"; exit 1' VERIFY_CMD='h=$(git rev-parse HEAD); echo "GREEN base=$h union=$h"' UNION_DIRS="$R" LOG_DIR="$WORK" BACKFILL_FILE="$WORK/b.txt" WAIT_SECS=0 bash "$SC/train_land.sh" t 1 2>&1); rc=$?
grep -q "^#1 data/pages.json$" "$WORK/paths.txt" && ! grep -q "pr merge" "$STUB/calls.log"; ok $? "(g) BROWSER_CMD sees UI_DATA_PATHS with the PR's path, nothing merged"
# (h) skipped: test-train-solo-port.sh builds the solo-eligible setup (yield ledger plus green checks) but it is too heavy to reuse here

echo "Tests: $pass/$((pass + fail))"
[ "$fail" -eq 0 ]
