# The train gate's short lock is removed only by its holder (perun_policy.gate_lock).
set +e  # the runner starts a ci-tests.d file with bash -e; the cases below read $? themselves
set -uo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
SC="$ROOT/.claude/skills/agentic-delivery/scripts"
WORK="$(mktemp -d "${TMPDIR:-/tmp}/perun-gate-lock-holder.XXXXXX")" || exit 1
trap 'find "$WORK" -depth -delete' EXIT
unset GIT_DIR GIT_WORK_TREE GIT_INDEX_FILE GIT_COMMON_DIR BASE_SHA RUN_CI_BASE PERUN_RUN_DIR
export GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL=/dev/null GIT_CEILING_DIRECTORIES="$WORK" PERUN_HEAVY_DIR="$WORK/hv/heavy"
pass=0 total=0
ok() { total=$((total + 1)); if [ "$1" -eq 0 ]; then pass=$((pass + 1)); echo "PASS  $2"; else echo "FAIL  $2"; fi; }
out="$(python3 - "$SC" "$WORK/d" <<'PY'
import os, sys, pathlib
sys.path.insert(0, sys.argv[1])
import perun_policy as pp
d = pathlib.Path(sys.argv[2]); f = d / ".gate.lock"
with pp.gate_lock(d):
    pass
print("own", f.exists())
with pp.gate_lock(d):
    f.unlink(); f.write_text("next holder")  # taken over as stale while we still ran
print("taken", f.exists())
PY
)"
grep -qx 'taken True' <<<"$out"; ok $? "a lock taken over by a second caller survives the first caller's exit"
grep -qx 'own False' <<<"$out"; ok $? "control: a caller's own lock is removed on exit"
echo "Tests: $pass/$total"
[ "$pass" -eq "$total" ]
