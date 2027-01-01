# readout_check.py: two arms that both recorded nothing do not pass as a comparison.
set +e  # the runner starts a ci-tests.d file with bash -e; the cases below read $? themselves
set -uo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
SC="$ROOT/.claude/skills/agentic-delivery/scripts"
WORK="$(mktemp -d "${TMPDIR:-/tmp}/perun-ga-readout-zero.XXXXXX")" || exit 1
trap 'find "$WORK" -depth -delete' EXIT
unset GIT_DIR GIT_WORK_TREE GIT_INDEX_FILE GIT_COMMON_DIR BASE_SHA RUN_CI_BASE PERUN_RUN_DIR
export GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL=/dev/null GIT_CEILING_DIRECTORIES="$WORK" PERUN_HEAVY_DIR="$WORK/hv/heavy"
pass=0 total=0
ok() { total=$((total + 1)); if [ "$1" -eq 0 ]; then pass=$((pass + 1)); echo "PASS  $2"; else echo "FAIL  $2"; fi; }
RC_PY="$ROOT/.claude/skills/growth-analytics/scripts/readout_check.py"
run() { printf '{"arms":{"control":{"n":500,"conversions":%s},"variant":{"n":500,"conversions":%s}},"run_days":14,"planned_days":14}' "$1" "$2" >"$WORK/r.json"; out="$(python3 "$RC_PY" "$WORK/r.json")"; rc=$?; }
run 0 0; [ "$rc" -eq 1 ] && grep -q '^FAIL arms: 0 conversions in both arms' <<<"$out"; ok $? "both arms with 0 conversions fail (rc=$rc)"
run 0 7; [ "$rc" -eq 0 ] && ! grep -q '^FAIL' <<<"$out"; ok $? "control: one arm with conversions is not flagged"
echo "Tests: $pass/$total"
[ "$pass" -eq "$total" ]
