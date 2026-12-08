# Regression test for the process-group kill in scripts/run-ci-tests.sh: a test whose child spawns a long-lived grandchild that holds stdout open must not
# outlive PERUN_TEST_TIMEOUT_S=2 (the runner returns within ~10 s with the timed-out line, a piped reader sees EOF, the grandchild is gone).
# Hermetic temp-repo fixture, offline. Prints PASS/FAIL per case and "Tests: P/N".
set +e
set -uo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
WORK="$(mktemp -d "${TMPDIR:-/tmp}/dcr-test-timeout-group.XXXXXX")" || exit 1
trap 'find "$WORK" -depth -delete' EXIT
unset GIT_DIR GIT_WORK_TREE GIT_INDEX_FILE GIT_COMMON_DIR BASE_SHA RUN_CI_BASE PERUN_TEST_TIMEOUT_S
export GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL=/dev/null GIT_CEILING_DIRECTORIES="$WORK" PIDF="$WORK/pid"
pass=0 total=0
ok() { total=$((total + 1)); if [ "$1" -eq 0 ]; then pass=$((pass + 1)); echo "PASS  $2"; else echo "FAIL  $2"; fi; }

d="$WORK/fx"
mkdir -p "$d/scripts/ci-tests.d" "$d/.claude/skills/agentic-delivery/scripts"
cp "$ROOT/scripts/run-ci-tests.sh" "$d/scripts/"
cp "$ROOT/.claude/skills/agentic-delivery/scripts/scrub_env.sh" "$d/.claude/skills/agentic-delivery/scripts/"
echo 'exit 0' >"$d/scripts/ci-gates.sh"; echo '# none' >"$d/.banlist.txt"
printf '%s\n' '(sleep 60 & echo $! >"$PIDF"; wait) &' 'sleep 60' >"$d/scripts/ci-tests.d/t.sh"  # grandchild inherits stdout; the test itself hangs too

s=$SECONDS
( cd "$d" && PERUN_TEST_TIMEOUT_S=2 bash scripts/run-ci-tests.sh 2>&1 | cat >"$WORK/out" )  # piped: EOF needs every holder of the pipe gone
took=$((SECONDS - s))
[ "$took" -lt 10 ] && grep -qF 'run-ci-tests: FAIL scripts/ci-tests.d/t.sh (timed out after 2s)' "$WORK/out"
ok $? "a hung test with a stdout-holding grandchild times out and the piped runner returns in ${took}s"
pid="$(cat "$PIDF" 2>/dev/null)"
[ -n "$pid" ] && ! kill -0 "$pid" 2>/dev/null; gone=$?
ok "$gone" "the grandchild is gone"
[ "$gone" -ne 0 ] && kill "$pid" 2>/dev/null

# (a) the test exits 0 but leaves a stdout-holding grandchild: a piped runner must still return, and the grandchild must be gone
printf '%s\n' '(sleep 60 & echo $! >"$PIDF"; wait) &' 'sleep 1' >"$d/scripts/ci-tests.d/t.sh"
s=$SECONDS; ( cd "$d" && PERUN_TEST_TIMEOUT_S=30 bash scripts/run-ci-tests.sh 2>&1 | cat >"$WORK/out" ); took=$((SECONDS - s))
pid="$(cat "$PIDF" 2>/dev/null)"
[ "$took" -lt 10 ] && [ -n "$pid" ] && ! kill -0 "$pid" 2>/dev/null; gone=$?
ok "$gone" "a test that exits 0 leaving a stdout-holding grandchild: the piped runner returns in ${took}s, grandchild gone"
[ "$gone" -ne 0 ] && kill "$pid" 2>/dev/null

# (b) SIGINT to the runner (its own job-control group) mid-test: nonzero exit within seconds, the test's group is gone
printf '%s\n' 'echo $$ >"$PIDF"' 'exec sleep 60' >"$d/scripts/ci-tests.d/t.sh"
rm -f "$PIDF"; set -m
( cd "$d" && PERUN_TEST_TIMEOUT_S=30 exec bash scripts/run-ci-tests.sh >"$WORK/out" 2>&1 ) &
rp=$!; set +m
for _ in 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15 16 17 18 19 20; do [ -s "$PIDF" ] && break; sleep 0.25; done
sleep 0.5; s=$SECONDS; kill -INT -- "-$rp" 2>/dev/null; wait "$rp"; rc=$?; took=$((SECONDS - s))
pid="$(cat "$PIDF" 2>/dev/null)"
[ "$rc" -ne 0 ] && [ "$took" -lt 10 ] && [ -n "$pid" ] && ! kill -0 "$pid" 2>/dev/null; gone=$?
ok "$gone" "SIGINT to the runner mid-test: exit $rc (nonzero) in ${took}s, the test's group is gone"
[ "$gone" -ne 0 ] && kill "$pid" 2>/dev/null

echo "Tests: $pass/$total"
[ "$pass" -eq "$total" ]
