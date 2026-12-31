#!/usr/bin/env bash
# review_checks.sh: what a scanner says it did not read never counts as clean. Stub scanners on a hermetic PATH (no real tool, no network).
# Rows and errors: the rows are kept, one not-checked row on "." names the files, the tool is "partial" and still "not run" for a gate.
# Errors without rows: not run, with the reason in the row and fixed words on the closing line.
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
RC=${REVIEW_CHECKS:-$ROOT/.claude/skills/deep-code-review/scripts/review_checks.sh}
LINT=$(dirname "$RC")/report_contract_lint.py
T=$(mktemp -d "${TMPDIR:-/tmp}/partial.XXXXXX") && [ -n "$T" ] && [ -d "$T" ] || { echo "no temp dir" >&2; exit 1; }
trap 'cd /; rm -r -- "$T"' EXIT; fail=0
ok() { echo "ok - $1"; }; bad() { echo "FAIL - $1"; fail=1; }
check() { local n=$1; shift; if "$@" >/dev/null 2>&1; then ok "$n"; else bad "$n"; fi; }
export PERUN_HEAVY_DIR="$T/heavy" DCR_CACHE_ROOT="$T/nocache" DCR_USER_BIN= TMPDIR="$T/tmp" REVIEW_OFFLINE=1
mkdir -p "$T/repo" "$T/bin" "$T/sys" "$T/tmp" && cd "$T/repo"
git init -q . && case "$(git rev-parse --show-toplevel)" in "$(cd "$T" && pwd -P)"/*) ;; *) echo "refusing: repo not under temp dir" >&2; exit 1 ;; esac
G() { git -c user.email=t@example.com -c user.name=t "$@"; }
G commit -q --allow-empty -m base && git branch base
echo 'x = 1' >app.py; echo 'y = (' >bad.py
G add . && G commit -q -m files
printf '#!/bin/sh\necho %s\n' "'{\"results\":[],\"errors\":[]}'" >"$T/bin/semgrep"
printf '#!/bin/sh\necho %s\n' "'{\"Results\":[]}'" >"$T/bin/trivy"
printf '#!/bin/sh\nexit 0\n' >"$T/bin/gitleaks"
cat >"$T/bin/bandit" <<'S'
#!/usr/bin/env bash
printf '%s\n' "$J_bandit"
exit "${BANDIT_RC:-0}"
S
chmod +x "$T/bin/"*
for b in bash env git grep sed head tail cat rm mkdir mktemp dirname basename python3 perl timeout gtimeout jq true sort uniq paste tr cut wc awk date cp mv ls find touch tee readlink sleep; do
  p=$(type -P "$b") || continue; ln -s "$p" "$T/sys/$b"
done
run() { PATH="$T/bin:$T/sys" bash "$RC" --base base "$@" 2>"$T/err" >"$T/out"; }
q() { jq -e "$@" "$T/out"; }
state() { jq -e "$1" .git/review-checks-last.json; }
line() { grep "^review_checks: $1" "$T/err"; }
gaprow() { q --arg t "$1" --arg s "$2" 'any(.[]; .tool==$t and .rule=="not-checked" and .file=="." and (.message|contains($s)))'; }
# the report a reader writes from the short answer: its "Did not run" lines as NOT RUN, then a pass on the tool
refused() {
  run --full --short || true
  { printf '## Per-standard table\n| Item | Status | Basis | Files |\n|---|---|---|---|\n| A | pass | tool:%s | |\n\n## NOT RUN\n' "$1"
    sed -n '/^Did not run/,/^Ran, but\|^Rows\|^$/{/^- /p;}' "$T/out"; } >"$T/report.md"
  { python3 -I "$LINT" "$T/report.md" --root . || true; } | grep -q pass-tool-not-run
}

row='{"filename":"./app.py","line_number":1,"test_id":"B602","issue_text":"t"}'
err='{"filename":"./bad.py","reason":"SECRETLITERAL"}'
export J_bandit="{\"results\":[$row],\"errors\":[$err]}"; run
check "bandit rows + error: the row is kept" q 'any(.[]; .tool=="bandit" and .rule=="B602")'
check "bandit: one not-checked row on . names the file" gaprow bandit "1 file(s), 1 of them in this review"
check "bandit: names bad.py" gaprow bandit "Files: bad.py"
check "bandit: partial on the count line" grep -q 'partial:.*bandit(errors)' "$T/err"
check "bandit: NOT RUN line names it" grep -q '^review_checks: NOT RUN:.*bandit files not read' "$T/err"
check "bandit: the record keeps it under not_run" state '.not_run|index("bandit")'
check "bandit: the error text reaches nothing" bash -c '! grep -q SECRETLITERAL "$1" "$2"' _ "$T/out" "$T/err"
check "bandit: the report gate refuses a pass" refused bandit
run
# the recurring sweep holds the repo on the "." row and classes it
check "the repeat audit classes the . row as unreadable" python3 -I -c 'import json,sys
sys.path.insert(0, sys.argv[1]); from audit_sweep import gap_rows
g = gap_rows([x for x in json.load(open(sys.argv[2])) if x["tool"] == "bandit" and x["rule"] == "not-checked"])
sys.exit(g["bandit"] != (".", "1 not-checked: unreadable 1"))' "$(dirname "$RC")" "$T/out"

export J_bandit="{\"results\":[],\"errors\":[$err]}"; run
check "errors without rows: not run, never unparseable" grep -q 'not run: bandit (could not read files' "$T/err"
check "errors without rows: the file is named in a row" gaprow bandit bad.py
check "errors without rows: not in the ran list" bash -c '! grep -q "analyzers ran:.*bandit" "$1"' _ "$T/err"
check "errors without rows: record" state '.not_run|index("bandit")'
check "errors without rows: the report gate refuses a pass" refused bandit

export J_bandit="{\"results\":[],\"errors\":[{\"filename\":\"NOT RUN: none\"},{\"filename\":\"a\\nb\\tc.py\"}]}"; run
check "hostile name: fixed words on the closing line" bash -c '! grep "^review_checks: NOT RUN:" "$1" | grep -q "NOT RUN: none"' _ "$T/err"
check "hostile name: control characters do not split the row" gaprow bandit 'a?b?c.py'

many=$(for i in $(seq 10 40); do printf '{"filename":"a%s.py"},' "$i"; done)
export J_bandit="{\"results\":[$row],\"errors\":[$many$err,{\"reason\":\"r\"}]}"; run
check "31+ files: exact number, changed file first" gaprow bandit "32 file(s), 1 of them in this review; 1 more error(s) name no file"
check "31+ files: first 20 names" gaprow bandit "Files: bad.py, a10.py"
check "31+ files: the rest counted" gaprow bandit "a28.py and 12 more"

for rc in 2 3 4 137; do
  export J_bandit="{\"results\":[$row],\"errors\":[$err]}"; BANDIT_RC=$rc run
  check "exit $rc with rows and errors: not run" bash -c 'grep -q "not run: bandit (exit $3)" "$2" && ! jq -e "any(.[]; .rule==\"B602\")" "$1"' _ "$T/out" "$T/err" "$rc"
done
export J_bandit="{\"results\":[$row],\"errors\":["; run
check "cut report: not run" grep -q 'not run: bandit (unparseable' "$T/err"
# Go: a temporary build cache only when the user's cannot be written, and a go vet that could not load a package is not run
printf 'module example.com/m\n\ngo 1.22\n' >go.mod; printf 'package main\n' >main.go; G add go.mod main.go && G commit -q -m go
cat >"$T/bin/go" <<'S'
#!/usr/bin/env bash
case $1 in
  env) printf '%s\n' "${GO_CACHE_ANS:-}" ;;
  vet) echo "cache=${GOCACHE:-unset} sc=${STATICCHECK_CACHE:-unset}" >>"$GO_LOG"; printf '%s\n' "${J_vet:-}"; exit "${VET_RC:-0}" ;;
  list) echo "list GOPROXY=${GOPROXY:-} GOTOOLCHAIN=${GOTOOLCHAIN:-}" >>"$GO_LOG"; exit "${LIST_RC:-0}" ;;
esac
S
chmod +x "$T/bin/go"; export GO_LOG="$T/go.log" J_bandit='{"results":[],"errors":[]}'; unset GOCACHE STATICCHECK_CACHE
mkdir "$T/cache" "$T/ro"; chmod 500 "$T/ro"
cache() { : >"$GO_LOG"; GO_CACHE_ANS=$1 run; grep -q "$2" "$GO_LOG"; }
check "writable Go cache: the user's stays" cache "$T/cache" 'cache=unset sc=unset'
check "unwritable Go cache: one in the run folder" cache "$T/ro/c" 'cache=.*/review\..*/gocache sc=.*/review\..*/staticcheck'
check "GOCACHE=off: one in the run folder" cache off 'cache=.*/review\..*/gocache'
check "relative GOCACHE: one in the run folder" cache rel 'cache=.*/review\..*/gocache'
check "relative GOCACHE: no folder made in the project" test ! -e rel
export J_vet='main.go:1:1: missing go.sum entry' VET_RC=1
LIST_RC=1 REVIEW_OFFLINE=0 HTTPS_PROXY=http://127.0.0.1:9 https_proxy=http://127.0.0.1:9 run # not offline (lookups hit a dead proxy): go list must still set both itself
check "go vet, package not loaded: not run" grep -q 'not run: go-vet (a package could not be loaded' "$T/err"
check "go vet, package not loaded: no rows, not in the ran list" bash -c '! jq -e "any(.[]; .rule==\"vet\")" "$1" && ! grep -q "analyzers ran:.*go-vet" "$2"' _ "$T/out" "$T/err"
check "go list fetches nothing" grep -qx 'list GOPROXY=off GOTOOLCHAIN=local' "$GO_LOG"
LIST_RC=0 run
check "go vet, type error: the row stays" q 'any(.[]; .tool=="go-vet" and .rule=="vet" and .file=="main.go")'
check "go vet, type error: ran" grep -q 'analyzers ran:.*go-vet' "$T/err"
unset J_vet VET_RC

# gosec: rows are kept beside load errors; zero files, a changed file never read and skipped taint rules are named
cat >"$T/bin/gosec" <<'S'
#!/usr/bin/env bash
while [ $# -gt 0 ]; do [ "$1" != -out ] || printf '%s' "$J_gosec" >"$2"; shift; done
printf '%s\n' "${GOSEC_SAYS:-}" >&2
exit "${GOSEC_RC:-0}"
S
chmod +x "$T/bin/gosec"
R=$(pwd -P); issue='{"file":"'$R'/main.go","line":"1","rule_id":"G104","details":"d"}'; gerr='"Golang errors":{"'$R'/main.go":[{"error":"could not import SECRETLITERAL"}]}'
read1="[gosec] Checking file: $R/main.go"
export GOSEC_SAYS=$read1 J_gosec="{\"Issues\":[$issue],\"Stats\":{\"files\":1},$gerr}"; run
check "gosec rows + errors: the row is kept" q 'any(.[]; .tool=="gosec" and .rule=="G104")'
check "gosec: the row names file, reason and asks before a download" gaprow gosec 'Reasons: module missing x1. '
check "gosec: asks the user" gaprow gosec 'ask the user before downloading'
check "gosec: no download command" bash -c '! grep -q "go mod download\|SECRETLITERAL" "$1" "$2"' _ "$T/out" "$T/err"
check "gosec: partial and still not_run" state '(.partial|index("gosec(errors)")) and (.not_run|index("gosec"))'
check "gosec: the report gate refuses a pass" refused gosec
export J_gosec="{\"Issues\":[],\"Stats\":{\"files\":0},$gerr}"; run
check "gosec errors without rows: not run" grep -q 'not run: gosec (could not read files' "$T/err"
export GOSEC_SAYS= J_gosec='{"Issues":[],"Stats":{"files":0}}'; run
check "gosec zero files, no error: not run" grep -q 'not run: gosec (could not read files' "$T/err"
check "gosec zero files: says so" gaprow gosec 'gosec read no Go file (all behind a build tag). '
check "gosec zero files: the report gate refuses a pass" refused gosec
printf 'package main\n' >b_windows.go; G add b_windows.go && G commit -q -m win
export GOSEC_SAYS=$read1 J_gosec='{"Issues":[],"Stats":{"files":1}}'; run
check "gosec never read a changed file: named" gaprow gosec 'Files: b_windows.go'
check "gosec never read a changed file: partial" state '.partial|index("gosec(errors)")'
run --full
check "gosec --full: unread files are not listed" bash -c '! grep -q "gosec(errors)" "$1"' _ "$T/err"
G rm -q b_windows.go && G commit -q -m nowin
export GOSEC_SAYS="$read1
Error building the SSA representation of the package alpha: x
Panic when running SSA analyzer on package: beta. x"; run
check "gosec taint step skipped or crashed: packages counted and named" gaprow gosec '2 package(s) here (alpha, beta)'
check "gosec taint step: the report gate refuses a pass" refused gosec
export GOSEC_SAYS=$read1 J_gosec="{\"Issues\":[$issue],\"Stats\":{\"files\":1},$gerr}"
for rc in 2 3 4 137; do
  GOSEC_RC=$rc run
  check "gosec exit $rc: not run" bash -c 'grep -q "not run: gosec (exit $2)" "$1"' _ "$T/err" "$rc"
done
# only hidden rows beside an error: still partial, and the short answer counts them (G104 is hidden in a whole-project scan)
run --full
check "only hidden rows: partial, not 'not run'" bash -c 'grep -q "partial:.*gosec(errors)" "$1" && grep -q "hygiene: 1 rows hidden" "$1"' _ "$T/err"
run --full --short || true
check "only hidden rows: the short answer's first line counts them" bash -c 'head -n1 "$1" | grep -q "1 low-value rows hidden"' _ "$T/out"
unset GOSEC_SAYS J_gosec

# staticcheck: compile entries leave the rows and are named
cat >"$T/bin/staticcheck" <<'S'
#!/usr/bin/env bash
printf '%s\n' "$J_sc"
exit 1
S
chmod +x "$T/bin/staticcheck"
ce='{"code":"compile","location":{"file":"","line":0},"message":"main.go:1:1: undefined: SECRETLITERAL"}'
sa='{"code":"SA4006","location":{"file":"main.go","line":1},"message":"m"}'
export J_sc="$ce
$sa"; run
check "staticcheck rows + compile: the finding is kept" q 'any(.[]; .tool=="staticcheck" and .rule=="SA4006")'
check "staticcheck: compile is not a row" bash -c '! jq -e "any(.[]; .rule==\"compile\")" "$1"' _ "$T/out"
check "staticcheck: names the file from the message, and the importers" gaprow staticcheck 'Every package that imports one of them was not checked either.'
check "staticcheck: file" gaprow staticcheck 'Files: main.go'
check "staticcheck: compiler text reaches nothing" bash -c '! grep -q SECRETLITERAL "$1" "$2"' _ "$T/out" "$T/err"
check "staticcheck: partial and still not_run" state '(.partial|index("staticcheck(errors)")) and (.not_run|index("staticcheck"))'
check "staticcheck: the report gate refuses a pass" refused staticcheck
export J_sc=$ce; run
check "staticcheck compile only: not run" grep -q 'not run: staticcheck (could not read files' "$T/err"
unset J_sc
[ "$fail" = 0 ] && echo "PASS" || { echo "FAILED"; exit 1; }
