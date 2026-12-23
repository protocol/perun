#!/usr/bin/env bash
# Tests for `scripts/run-ci-tests.sh --list-affected` on large changes (selection must not grow with files x tests: one generated commit of
# about 86,000 files ran for hours) and for whole-tree readers (a test that globs the repo runs on any change). Hermetic temp repo, offline.
# Time bounds are processor seconds of the runner and its children, so a busy machine does not fail them. Prints PASS/FAIL and "Tests: P/N".
set -uo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
WORK="$(mktemp -d "${TMPDIR:-/tmp}/dcr-test-scale.XXXXXX")"
trap 'rm -rf "$WORK"' EXIT
unset GIT_DIR GIT_WORK_TREE GIT_INDEX_FILE GIT_COMMON_DIR BASE_SHA RUN_CI_BASE PERUN_AFFECTED_MAX
export GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL=/dev/null
pass=0 total=0
ok() { total=$((total + 1)); if [ "$1" -eq 0 ]; then pass=$((pass + 1)); echo "PASS  $2"; else echo "FAIL  $2"; fi; }

R="$WORK/repo"
mkdir -p "$R/scripts/ci-tests.d" "$R/data"
cp "$ROOT/scripts/run-ci-tests.sh" "$R/scripts/"
for i in $(seq 1 60); do echo "# covers data/none-$i" >"$R/scripts/ci-tests.d/t$i.sh"; done
echo '# covers f7.txt' >"$R/scripts/ci-tests.d/named.sh"
# whole-tree readers, written in two parts so that the rule does not match this file
echo 'find "$RO''OT" -name "*.cfg"' >"$R/scripts/ci-tests.d/walks.sh"
echo 'python3 scripts/test_globs.py' >"$R/scripts/ci-tests.d/globs.sh"
echo 'bad = list(RO''OT.glob("*.cfg"))' >"$R/scripts/test_globs.py"
for d in SKI''LLS SCRI''PTS; do  # globs through a named subtree of the repo
  echo "python3 scripts/test_$d.py" >"$R/scripts/ci-tests.d/$d.sh"; echo "bad = list($d.glob('*.cfg'))" >"$R/scripts/test_$d.py"
done
echo 'find "$RO''OT" -name "*.cfg"' >"$R/scripts/ci-tests.d/standards-coverage.sh"  # one of the slow ones left to CI
echo '["git", "gr''ep", "x", "."]' >"$R/scripts/ci-tests.d/ggrep.sh"  # each matches one part of the rule only
echo '["git", "ls-fi''les"], cwd=RO''OT' >"$R/scripts/ci-tests.d/lsf.sh"
git -C "$R" init -q && git -C "$R" add -A && git -C "$R" -c user.email=t@example.com -c user.name=T commit -qm base
BASE="$(git -C "$R" rev-parse HEAD)"

# list: run --list-affected; sets RC, OUT and CPU (processor seconds, rounded up)
list() {
  OUT="$(cd "$R" && python3 -c 'import math, resource, subprocess, sys
r = subprocess.run(sys.argv[1:], capture_output=True, text=True, timeout=600)
u = resource.getrusage(resource.RUSAGE_CHILDREN)
print(r.stdout + r.stderr + "CPU %d" % math.ceil(u.ru_utime + u.ru_stime)); sys.exit(r.returncode)' bash scripts/run-ci-tests.sh --list-affected "$BASE" 2>&1)"; RC=$?
  CPU="$(sed -n 's/^CPU //p' <<<"$OUT")"
}
sel() { grep '^selected: ' <<<"$OUT" | sed 's#.*/##' | LC_ALL=C sort | tr '\n' ' '; }

echo 1 >"$R/unrelated.txt"; list
[ "$RC" -eq 0 ] && [ "$(sel)" = "SCRIPTS.sh SKILLS.sh ggrep.sh globs.sh lsf.sh walks.sh " ]
ok $? "an unrelated change selects the tests that read the whole tree, directly or through the test file they run"
grep -q '^LEFT TO CI: scripts/ci-tests.d/standards-coverage.sh' <<<"$OUT"
ok $? "a slow whole-tree reader is named as left to CI"

cr="$R/Icon"$'\r'; : >"$cr"; list; mv "$cr" "$WORK/"  # macOS writes such a file into folders with a custom icon
[ "$RC" -eq 0 ]
ok $? "a changed path with a carriage return does not stop the run"

chmod 000 "$R/scripts/test_globs.py"; list; chmod 644 "$R/scripts/test_globs.py"
[ "$RC" -ne 0 ] && grep -q 'FAIL --affected: cannot match changed files' <<<"$OUT"
ok $? "a matcher that cannot read a test file fails the run instead of selecting nothing"

# many COUNT: COUNT untracked files data/f<i>.txt
many() { python3 -c 'import sys; [open("%s/f%d.txt" % (sys.argv[1], i), "w").close() for i in range(1, int(sys.argv[2]) + 1)]' "$R/data" "$1"; }
many 1500; list
[ "$RC" -eq 0 ] && [ "$(sel)" = "SCRIPTS.sh SKILLS.sh ggrep.sh globs.sh lsf.sh named.sh walks.sh " ] && [ "${CPU:-999}" -le 8 ]
ok $? "1500 changed files (under the limit): matched by name in ${CPU:-?} processor seconds (limit 8)"
many 6000; list
[ "$RC" -eq 0 ] && grep -q '6001 changed files, more than 2000' <<<"$OUT" && grep -q 'affected: 68 of 68 tests' <<<"$OUT" && [ "${CPU:-999}" -le 10 ]
ok $? "6000 changed files: says so and selects every test in ${CPU:-?} processor seconds (limit 10)"

echo 'echo "GATES $*"; exit 1' >"$R/scripts/ci-gates.sh"; : >"$R/scripts/test-ci-gates.sh"; : >"$R/.banlist.txt"; list  # still over the limit
grep -q '^selected: scripts/test-ci-gates.sh$' <<<"$OUT"; ok $? "a very large change to ci-gates.sh also selects its own tests"
OUT="$(cd "$R" && bash scripts/run-ci-tests.sh --affected "$BASE" 2>&1)"  # the stub gate prints its arguments and stops the run
grep -q '^GATES privacy --banlist .banlist.txt -- \.$' <<<"$OUT"; ok $? "a very large change scans the whole tree for privacy"
echo "Tests: $pass/$total"
[ "$pass" -eq "$total" ]
