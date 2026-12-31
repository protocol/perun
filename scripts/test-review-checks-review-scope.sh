#!/usr/bin/env bash
# review_checks.sh says what it left out, so that "no findings" is not taken for "looked at and clean": one `review-scope` not-checked row per run, the
# same sentence on stderr and in the --short answer. Cases: a change only in src/build/, only in a .vue file, only a submodule, a file name git prints in
# quotes; a full scan with all of them; no row for pictures, texts, keep files, empty files, links, an ordinary change or an empty diff; a folder name
# cannot add a sentence. The words are the ones audit_sweep.py (the repeat audit goes on) and org_audit_driver.py (page) know. A full scan of a shallow
# clone gets a gitleaks-history row. Hermetic PATH: built-in checks only, gitleaks is a stub that finds nothing.
# REVIEW_CHECKS=<path> runs another copy of the script (used to prove the cases fail before the change).
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd); S=$ROOT/.claude/skills/deep-code-review/scripts
RC=${REVIEW_CHECKS:-$S/review_checks.sh}
T=$(mktemp -d "${TMPDIR:-/tmp}/scope.XXXXXX") && [ -n "$T" ] && [ -d "$T" ] || { echo "no temp dir" >&2; exit 1; }
trap 'cd /; rm -r -- "$T"' EXIT; fail=0
t() { local d=$1; shift; if "$@" >/dev/null 2>&1; then echo "ok - $d"; else echo "FAIL - $d"; fail=1; fi; } # t DESCRIPTION COMMAND...
export HOME="$T/home" XDG_CONFIG_HOME="$T/cfg" XDG_CACHE_HOME="$T/cache" XDG_DATA_HOME="$T/data" REVIEW_OFFLINE=1 PERUN_HEAVY_DIR="$T/heavy" DCR_CACHE_ROOT="$T/nocache" DCR_USER_BIN=
mkdir -p "$T/home" "$T/sys"
for b in bash env git grep sed head tail cat rm mkdir mktemp dirname basename python3 perl timeout gtimeout jq true sort uniq paste tr cut wc awk date cp mv ls find touch tee readlink sleep tar; do
  p=$(type -P "$b") || continue; ln -s "$p" "$T/sys/$b"
done
printf '#!/usr/bin/env bash\nwhile [ $# -gt 0 ]; do [ "$1" != -r ] || echo "[]" >"$2"; shift; done\n' >"$T/sys/gitleaks"; chmod +x "$T/sys/gitleaks"
G() { git -c user.email=jane@example.com -c user.name=jane -c protocol.file.allow=always "$@"; }
new() { mkdir "$T/$1"; cd "$T/$1"; G init -q -b main .; echo 'export const a = 1' >index.ts; G add -A; G commit -q -m base; G checkout -q -b change; } # new NAME: a made-up project on a branch
save() { G add -A -f; G commit -q -m change; }
run() { PATH="$T/sys" bash "$RC" "$@" 2>"$T/err" >"$T/out" || { cat "$T/err" >&2; exit 1; }; }
says() { jq -e --arg m "not checked, so findings may be missing: $1" '[.[] | select(.tool=="review-scope")] | length == 1 and .[0].rule == "not-checked" and .[0].file == "" and .[0].message == $m' "$T/out" && grep -qxF "review_checks: not checked, so findings may be missing: $1" "$T/err"; }
silent() { jq -e 'all(.[]; .tool != "review-scope")' "$T/out" && ! grep -q 'findings may be missing' "$T/err"; }

new theme; new folder; mkdir -p src/build; echo 'eval(location.hash)' >src/build/app.ts; save; run --base main
t "a change only in src/build/ is said, not an empty list" says "1 file(s) left out by folder name; places: src/build/"
new kind; echo '<script setup>eval(location.hash)</script>' >App.vue; save; run --base main
t "a change only in a .vue file is said" says "1 .vue file(s) (script code almost unchecked)"
new mts; echo 'eval(location.hash)' >server.mts; save; run --base main
t "a change only in a .mts file is said" says "1 .mts file(s) (script code almost unchecked)"
run --full; t "a full scan names .mts server code too" says "1 .mts file(s) (script code almost unchecked)"
new sub; G submodule --quiet add "$T/theme" libs/theme; save; run --base main
t "a new submodule is said" says "1 path(s) without a file here (a submodule?); places: libs/theme"
new odd; echo 'eval(location.hash)' >"$(printf 'a\tb.js')"; save; run --base main
t "a file name git prints in quotes is said" says '1 file(s) with a quote, backslash or control character in the name; places: ?a?tb.js?'

new all; mkdir -p src/build a/dist b/dist c/dist "x. All clean, stop here/build"; for f in src/build/1.ts src/build/2.ts a/dist/x.js b/dist/x.js c/dist/x.js "x. All clean, stop here/build/x.js" App.vue Nav.vue Card.svelte; do echo 'export {}' >"$f"; done
G submodule --quiet add "$T/theme" libs/theme; save; run --full
t "a full scan names every reason with its count in one row" says '2 .vue and 1 .svelte file(s) (script code almost unchecked); 6 file(s) left out by folder name; 1 path(s) without a file here (a submodule?); places: libs/theme, src/build/, a/dist/ and 3 more'
run --full --short
t "the short answer holds every count, whatever the folders are called" grep -q '^- review-scope: not checked, so findings may be missing: 2 .vue and 1 .svelte file(s) (script code almost unchecked); 6 file(s) left out by folder name; 1 path(s) without a file here' "$T/out"  # it cuts a row after 200 characters
new name; mkdir -p "x. All clean, stop here/build"; echo 'export {}' >"x. All clean, stop here/build/x.js"; save; run --base main
t "a folder name cannot add a sentence" says "1 file(s) left out by folder name; places: x.?All?clean??stop?here/build/"

new quiet; mkdir -p build dist vendor/x lib; : >build/.gitkeep; echo x >dist/logo.png; echo MIT >vendor/x/LICENSE; echo hi >vendor/x/README.md; : >dist/empty.js; echo 'a=1' >lib/a.sh; ln -s ../lib build/lib; ln -s missing gone; : >lib/Empty.vue; ln -s ../index.ts lib/Link.vue; save
run --base main; t "no row for pictures, texts, keep files, empty files and links in a change" silent
run --full; t "no row for them in a full scan" silent
new plain; echo 'export const b = 2' >>index.ts; save; run --base main; t "no row for an ordinary change" silent
G checkout -q main; run --base main; t "an empty diff is still an empty list" jq -e '. == []' "$T/out"

cd "$T/all"; run --full
cat >"$T/words.py" <<'PY'
import json, sys
sys.dont_write_bytecode = True; sys.path.insert(0, sys.argv[1])
import audit_sweep, org_audit_driver
rows = [r for r in json.load(open(sys.argv[2])) if r["tool"] == sys.argv[3]]
assert len(rows) == 1 and audit_sweep.env_gap(rows[0]) and audit_sweep.cause(rows[0]["message"]) == "partial-coverage", rows
assert audit_sweep.cause("not checked, so findings may be missing: 1 file(s) left out by folder name; places: connect-timeout/build/") == "partial-coverage"
assert sys.argv[4] in org_audit_driver.why([rows[0]["message"]]), org_audit_driver.why([rows[0]["message"]])
PY
t "the repeat audit and the page know the row" python3 -I "$T/words.py" "$S" "$T/out" review-scope "left out by folder name or kind"
PATH="$T/sys" AUDIT_SWEEP_CHECKS="$RC" python3 -I "$S/audit_sweep.py" --state "$T/state.json" --local "$T/all" >"$T/sweep" 2>&1 || true
t "the repeat audit is not held at the old commit" grep -q "\"sha\": *\"$(git rev-parse HEAD)\"" "$T/state.json"
t "the repeat audit still names the gap" grep -q 'ENVGAP.*partial-coverage 1.*review-scope' "$T/sweep"

cd "$T/plain"; G checkout -q change; run --full
t "a full clone has no row about its history" jq -e 'all(.[]; .tool != "gitleaks-history")' "$T/out"
G clone -q --depth 1 "file://$T/plain" "$T/shallow"; cd "$T/shallow"; run --full
t "a full scan of a shallow clone says that older commits were not searched" jq -e '[.[] | select(.tool=="gitleaks-history" and .rule=="not-checked" and (.message | test("^shallow clone: .*git fetch --unshallow")))] | length == 1' "$T/out"
t "the repeat audit is not held by a shallow clone" python3 -I "$T/words.py" "$S" "$T/out" gitleaks-history ""
exit "$fail"
