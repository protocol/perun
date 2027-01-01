#!/usr/bin/env bash
# A fired guard leaves one dated line naming only the guard (#1592): no command or path, bounded, switchable,
# and a log that cannot be written changes nothing. Run: bash scripts/test-rail-log.sh
set -u
cd "$(dirname "$0")/.." || exit 1
S=$PWD/.claude/skills/agentic-delivery/scripts
T=$(mktemp -d "${TMPDIR:-/tmp}/rail-log.XXXXXX") || exit 1
trap 'rm -rf "$T"' EXIT
export HOME="$T/home" PYTHONDONTWRITEBYTECODE=1
unset PERUN_RAIL_LOG
LOG=$HOME/.cache/perun/rail-fire.log
pass=0 fail=0
ok() { if [ "$1" = 0 ]; then pass=$((pass+1)); else fail=$((fail+1)); echo "FAIL: $2"; fi; }
run() { printf '%s' "$1" | python3 "$S/$2.py" >/dev/null 2>&1; echo $?; }
today=$(date +%Y-%m-%d)
deny='{"tool_name":"Bash","tool_input":{"command":"git commit --no-verify -m secretword"}}'

run '{"tool_name":"Bash","tool_input":{"command":"git status"}}' bypass_guard >/dev/null
[ ! -e "$LOG" ]; ok $? "a guard that did not fire writes nothing"
[ "$(run "$deny" bypass_guard)" = 2 ]; ok $? "the guard still denies"
grep -qx "$today bypass_guard" "$LOG"; ok $? "a fired guard leaves a dated line"
run "$deny" bypass_guard >/dev/null
[ "$(wc -l < "$LOG" | tr -d ' ')" = 2 ]; ok $? "one line per guard plus the start day, however often it fires"
! grep -qvE '^[0-9]{4}-[0-9]{2}-[0-9]{2} [a-z_]+$' "$LOG"; ok $? "only a day and a name: no command, no path"
[ "$(run '{"tool_name":"Bash","tool_input":{"command":"rm -rf /"}}' destructive_guard)" = 2 ] && grep -qx "$today destructive_guard" "$LOG"; ok $? "the destructive guard records its deny"

[ "$(PERUN_RAIL_LOG=off HOME=$T/off run "$deny" bypass_guard)" = 2 ] && [ ! -e "$T/off/.cache/perun/rail-fire.log" ]; ok $? "PERUN_RAIL_LOG=off records nothing and still denies"
: > "$T/plainfile"
[ "$(PERUN_RAIL_LOG=$T/plainfile/x.log run "$deny" bypass_guard)" = 2 ]; ok $? "a log that cannot be written never changes the verdict"

out=$(python3 "$S/rail_log.py"); case $out in *"less than 30 days"*) r=0 ;; *) r=1 ;; esac; ok $r "a young log does not call a guard stale"
printf '2001-01-01 since\n2001-02-03 heavy_gate\n%s bypass_guard\n' "$today" > "$LOG"
out=$(python3 "$S/rail_log.py")
case $out in *"heavy_gate  last=2001-02-03"*"stamp_guard  last=never"*) r=0 ;; *) r=1 ;; esac; ok $r "the command lists guards quiet for 30 days"
case $out in *"bypass_guard  last="*) r=1 ;; *) r=0 ;; esac; ok $r "a guard that fired today is not listed"

rep=$(bash scripts/ci-gates.sh guard-registry --report --days 60 --registry scripts/guard-registry.tsv .)
printf '%s\n' "$rep" | grep -qE 'stamp_guard\.py .*newest=never'; ok $? "the registry report reads the shared log per guard"
printf '%s\n' "$rep" | grep -qE 'bypass_guard\.py .*log='; [ $? != 0 ]; ok $? "the registry report does not list a guard that just fired"

python3 - "$S" <<'PY'; ok $? "every listed guard records under its name and its registry row names the log"
import sys
sys.path.insert(0, sys.argv[1])
import rail_log
reg = open("scripts/guard-registry.tsv", encoding="utf-8").read().splitlines()
for n in rail_log.NAMES[1:]:  # the first is the plugin's audit gate: another skill, no registry row
    assert f'"{n}"' in open(f"{sys.argv[1]}/{n}.py", encoding="utf-8").read(), n
    assert any(l.startswith(f"hook:agentic-delivery/{n}.py\t") and (l.endswith("rail-fire.log") or n == "reply_cap") for l in reg), n  # reply_cap keeps its own fire log
PY
echo "Tests: $pass/$((pass+fail))"
[ "$fail" = 0 ]
