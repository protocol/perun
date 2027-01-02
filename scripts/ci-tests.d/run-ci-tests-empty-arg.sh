# run-ci-tests.sh with an empty argument (an empty selection) stops instead of running the whole suite.
set +e  # the runner starts a ci-tests.d file with bash -e; the cases below read $? themselves
set -uo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
SC="$ROOT/.claude/skills/agentic-delivery/scripts"
WORK="$(mktemp -d "${TMPDIR:-/tmp}/perun-run-ci-tests-empty-arg.XXXXXX")" || exit 1
trap 'find "$WORK" -depth -delete' EXIT
unset GIT_DIR GIT_WORK_TREE GIT_INDEX_FILE GIT_COMMON_DIR BASE_SHA RUN_CI_BASE PERUN_RUN_DIR
export GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL=/dev/null GIT_CEILING_DIRECTORIES="$WORK" PERUN_HEAVY_DIR="$WORK/hv/heavy"
pass=0 total=0
ok() { total=$((total + 1)); if [ "$1" -eq 0 ]; then pass=$((pass + 1)); echo "PASS  $2"; else echo "FAIL  $2"; fi; }
# fix NAME: a fixture repo with the real runner and env scrubber and a stub privacy gate
fix() {
  local d="$WORK/$1"
  mkdir -p "$d/scripts/ci-tests.d" "$d/.claude/skills/agentic-delivery/scripts"
  cp "$ROOT/scripts/run-ci-tests.sh" "$d/scripts/"
  cp "$SC/scrub_env.sh" "$d/.claude/skills/agentic-delivery/scripts/"
  echo 'exit 0' >"$d/scripts/ci-gates.sh"; echo '# none' >"$d/.banlist.txt"
}
fix r; echo 'echo ran >"'"$WORK"'/ran"' >"$WORK/r/scripts/ci-tests.d/t.sh"
out="$(cd "$WORK/r" && bash scripts/run-ci-tests.sh "" 2>&1)"; rc=$?
[ "$rc" -eq 2 ] && grep -q 'nothing selected, stop' <<<"$out" && [ ! -e "$WORK/ran" ]; ok $? "an empty argument runs nothing and says so (rc=$rc)"
(cd "$WORK/r" && bash scripts/run-ci-tests.sh) >/dev/null 2>&1; [ -e "$WORK/ran" ]; ok $? "control: no argument still runs the whole suite"
echo "Tests: $pass/$total"
[ "$pass" -eq "$total" ]
