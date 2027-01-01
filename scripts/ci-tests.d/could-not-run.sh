# A check that could not run says so, with exit 69, and is not reported as failed (stage_run.py, train_flake.sh, run-ci-tests.sh).
set +e  # the runner starts a ci-tests.d file with bash -e; the cases below read $? themselves
set -uo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
SC="$ROOT/.claude/skills/agentic-delivery/scripts"
WORK="$(mktemp -d "${TMPDIR:-/tmp}/perun-could-not-run.XXXXXX")" || exit 1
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
stage() { out="$(python3 "$SC/stage_run.py" --name s --timeout 1 --wait 30 -- "$@" 2>&1)"; rc=$?; }
stage bash -c 'perun-no-such-tool'; [ "$rc" -eq 69 ] && grep -q 'COULD NOT RUN' <<<"$out"; ok $? "a missing tool inside the command: exit 69 (rc=$rc)"
stage "$WORK/absent"; [ "$rc" -eq 69 ] && grep -q 'COULD NOT RUN' <<<"$out" && ! grep -q Traceback <<<"$out"; ok $? "a command that cannot be started: exit 69 (rc=$rc)"
stage bash -c 'exit 1'; [ "$rc" -eq 1 ] && ! grep -q 'COULD NOT RUN' <<<"$out"; ok $? "control: a failing command stays a failure"
RERUN_CMD='perun-no-such-tool' bash "$SC/train_flake.sh" --one x >/dev/null 2>&1; rc=$?; [ "$rc" -eq 125 ]; ok $? "a re-run that could not run is infra, not a real failure (rc=$rc)"
runner() { fix "$1"; printf '%s\n' "$2" >"$WORK/$1/scripts/ci-tests.d/a.sh"; [ -z "${3:-}" ] || printf '%s\n' "$3" >"$WORK/$1/scripts/ci-tests.d/b.sh"
  out="$(cd "$WORK/$1" && bash scripts/run-ci-tests.sh 2>&1)"; rc=$?; }
runner tool 'perun-no-such-tool'; [ "$rc" -eq 69 ] && grep -q '^run-ci-tests: COULD NOT RUN scripts/ci-tests.d/a.sh (a command is missing' <<<"$out"; ok $? "runner: a missing tool is COULD NOT RUN, exit 69 (rc=$rc)"
runner disk 'echo "write: No space left on device"; exit 1'; [ "$rc" -eq 69 ] && grep -q 'COULD NOT RUN .*no space left' <<<"$out"; ok $? "runner: a full disk is COULD NOT RUN, exit 69 (rc=$rc)"
runner red 'exit 1'; [ "$rc" -eq 1 ] && grep -q '^run-ci-tests: FAIL scripts/ci-tests.d/a.sh' <<<"$out" && ! grep -q 'COULD NOT RUN' <<<"$out"; ok $? "control: a failing test stays FAIL, exit 1"
runner both 'perun-no-such-tool' 'exit 1'; [ "$rc" -eq 1 ]; ok $? "a real failure next to a check that could not run still exits 1"
echo "Tests: $pass/$total"
[ "$pass" -eq "$total" ]
