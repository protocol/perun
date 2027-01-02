#!/usr/bin/env bash
# One line per fire, stopped or said, so a noisy guard shows as well as a silent one (#1592): names only, capped,
# and never a change to what the guard does. Run: bash scripts/test-rail-count.sh
set -u
cd "$(dirname "$0")/.." || exit 1
S=$PWD/.claude/skills/agentic-delivery/scripts
T=$(mktemp -d "${TMPDIR:-/tmp}/rail-count.XXXXXX") || exit 1
trap 'chmod -R u+w "$T"; rm -rf "$T"' EXIT
export HOME="$T/home" XDG_CACHE_HOME="$T/home/.cache" PYTHONDONTWRITEBYTECODE=1
unset PERUN_RAIL_LOG PIPE_MASK_MODE CLAUDE_PROJECT_DIR
DIR=$HOME/.cache/perun; LOG=$DIR/rail-count.log
pass=0 fail=0
ok() { if [ "$1" = 0 ]; then pass=$((pass+1)); else fail=$((fail+1)); echo "FAIL: $2"; fi; }
run() { printf '%s' "$1" | python3 "$S/$2.py" 2>/dev/null; }
today=$(date +%Y-%m-%d)
deny='{"tool_name":"Bash","tool_input":{"command":"git commit --no-verify -m secretword"}}'
pipe='{"tool_name":"Bash","tool_input":{"command":"pytest secretword | tail -3"}}'

run '{"tool_name":"Bash","tool_input":{"command":"git status"}}' pipe_mask_guard >/dev/null
[ ! -e "$LOG" ]; ok $? "a silent guard writes nothing"
before=$(run "$pipe" pipe_mask_guard); run "$deny" bypass_guard >/dev/null; run "$deny" bypass_guard >/dev/null
[ "$(grep -cx "$today bypass_guard stopped" "$LOG")" = 2 ]; ok $? "every stop is one line"
grep -qx "$today pipe_mask_guard said" "$LOG"; ok $? "advice is recorded as said"
grep -qx "$today pipe_mask_guard" "$DIR/rail-fire.log"; ok $? "advice also moves the last-fired day"
! grep -qvE '^[0-9]{4}-[0-9]{2}-[0-9]{2} [a-z_]+ (stopped|said)$' "$LOG"; ok $? "only a day, a name and a kind"
out=$(python3 "$S/rail_log.py")
case $out in *"bypass_guard  stopped 2  said 0"*"pipe_mask_guard  stopped 0  said 1"*"no reason to remove a guard"*) r=0 ;; *) r=1 ;; esac
ok $r "the report counts per guard and warns against removing a quiet one"

printf '2001-01-01 bypass_guard stopped\n2999-01-01 heavy_gate said\n' >> "$LOG"
out=$(python3 "$S/rail_log.py")
case $out in *"bypass_guard  stopped 2 "*"1 lines are dated after today"*) r=0 ;; *) r=1 ;; esac; ok $r "old lines are out of the window, future ones are named"

python3 - "$S" <<'PY'; ok $? "a selftest run is not a fire"
import sys
sys.path.insert(0, sys.argv[1])
import rail_log
sys.argv = ["x", "--selftest"]
rail_log.fired("stall_guard")
assert "stall_guard" not in open(rail_log.count_path(rail_log.log_path())).read()
PY
python3 - "$S" <<'PY'; ok $? "the count file never passes 2000 lines and keeps the newest"
import sys
sys.path.insert(0, sys.argv[1])
import rail_log
path = rail_log.count_path(rail_log.log_path())
for i in range(4000):
    rail_log.fired("lane_cap", "said")
    if i % 97 == 0:
        assert len(open(path).read().splitlines()) <= 2000
rail_log.fired("freeze_hook")
lines = open(path).read().splitlines()
assert len(lines) <= 2000 and lines[-1].endswith("freeze_hook stopped"), len(lines)
PY

: > "$LOG"
for i in 1 2; do (for _ in $(seq 15); do run "$pipe" pipe_mask_guard >/dev/null; done) & done; wait
! grep -qvE '^[0-9-]{10} pipe_mask_guard said$' "$LOG" && [ "$(wc -l < "$LOG" | tr -d ' ')" = 30 ]; ok $? "two sessions at once keep whole lines"

chmod a-w "$DIR" "$LOG" "$DIR/rail-fire.log"
[ "$(run "$pipe" pipe_mask_guard)" = "$before" ]; ok $? "a read-only folder changes nothing a guard says"
run "$deny" bypass_guard >/dev/null; [ $? = 2 ]; ok $? "a read-only folder changes nothing a guard stops"
chmod -R u+w "$DIR"
[ "$(PERUN_RAIL_LOG=off HOME=$T/off run "$pipe" pipe_mask_guard)" = "$before" ] && [ ! -e "$T/off" ]; ok $? "PERUN_RAIL_LOG=off writes neither file"
mkdir "$T/cwd"
(cd "$T/cwd" && python3 - "$S" <<'PY'); ok $? "no home to expand: nothing is written into the project"
import os, sys
sys.path.insert(0, sys.argv[1])
import rail_log
os.path.expanduser = lambda p: p
rail_log.fired("bypass_guard")
assert os.listdir(".") == []
PY
grep -q 'rail_log.fired("audit_report_gate")' .claude/skills/deep-code-review/scripts/audit_report_gate.py; ok $? "the plugin's audit report gate records its block"
echo "Tests: $pass/$((pass+fail))"
[ "$fail" = 0 ]
