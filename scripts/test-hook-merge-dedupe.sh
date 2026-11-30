#!/usr/bin/env bash
# Installer hook merge: a template hook already present in another spelling (quotes, absolute path,
# timeout) must not be added again, a partly overlapping group gains only its missing hooks; a second install changes nothing.
# Works on $TMPDIR copies only; never reads or writes a real settings file.
set -uo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SC="$ROOT/.claude/skills/agentic-delivery/scripts"
command -v jq >/dev/null 2>&1 || { echo "SKIP  jq missing"; exit 0; }
W="$(mktemp -d "${TMPDIR:-/tmp}/dcr-test-hookdedupe.XXXXXX")"
trap '[ -n "$W" ] && rm -rf "$W"' EXIT
export DCR_NO_PROBE=1
fail=0; n=0
ok() { n=$((n+1)); if [ "$1" -eq 0 ]; then echo "PASS  $2"; else echo "FAIL  $2"; fail=$((fail+1)); fi; }
# Repeated (event, matcher, quote-free command) triples in one settings file.
pairs() { jq '[.hooks | to_entries[] | .key as $e | .value[] | (.matcher // "") as $m | .hooks[] | "\($e)|\($m)|\(.command | gsub("\""; ""))"] | group_by(.) | map(select(length > 1)) | length' "$1"; }
hooksum() { jq -S -c '.hooks' "$1"; }

mkdir -p "$W/a/.claude"; echo '{}' >"$W/a/.claude/settings.local.json"
S="$W/a/.claude/settings.local.json"
bash "$ROOT/install.sh" --with-delivery --apply-operating-layer "$W/a" >/dev/null 2>&1
# Respell every Stop and UserPromptSubmit hook: quotes dropped, own timeout (a user's edit).
jq '.hooks |= with_entries(if .key == "Stop" or .key == "UserPromptSubmit" then .value |= map(.hooks |= map(.command |= gsub("\""; "") | .timeout = 99)) else . end)' "$S" >"$S.t" && mv "$S.t" "$S"
before="$(hooksum "$S")"; total_before="$(jq '[.hooks[][].hooks[]] | length' "$S")"
echo "pairs before re-install: $(pairs "$S") (commands: $total_before)"
bash "$ROOT/install.sh" --with-delivery --apply-operating-layer "$W/a" >/dev/null 2>&1
echo "pairs after re-install:  $(pairs "$S") (commands: $(jq '[.hooks[][].hooks[]] | length' "$S"))"
[ "$(pairs "$S")" = 0 ]; ok $? "re-install adds no second spelling (0 repeated pairs)"
[ "$(hooksum "$S")" = "$before" ]; ok $? "respelled entries kept unchanged, nothing added"
jq -e '[.hooks.Stop[].hooks[] | select(.timeout == 99)] | length > 0' "$S" >/dev/null; ok $? "user timeout kept"
bash "$ROOT/install.sh" --with-delivery --apply-operating-layer "$W/a" >/dev/null 2>&1
[ "$(hooksum "$S")" = "$before" ]; ok $? "second run changes nothing"

# Self-check: red on a settings file with a repeated pair, quiet on a clean one.
python3 "$SC/operating_selfcheck.py" --settings "$S" --project "$W/a" 2>/dev/null | grep -q '^hook-duplicates: none'; ok $? "selfcheck: clean file reports none"
jq '.hooks.Stop += [.hooks.Stop[0] | .hooks[0].command |= gsub("\""; "") ]' "$S" >"$W/dup.json"
python3 "$SC/operating_selfcheck.py" --settings "$W/dup.json" --project "$W/a" 2>/dev/null | grep -q '^hook-duplicates: RED'; ok $? "selfcheck: repeated pair reports RED"

# --- Hook-by-hook cases: each runs the real install.sh from a copy of the repo on a fresh $TMPDIR settings file. ---
R="$W/repo"; mkdir -p "$R"; cp "$ROOT/install.sh" "$R/"; ln -s "$ROOT/scripts" "$R/scripts"; cp -R "$ROOT/.claude" "$R/.claude"
echo '{}' >"$W/b.json"; mkdir -p "$W/b/.claude"; cp "$W/b.json" "$W/b/.claude/settings.local.json"
bash "$R/install.sh" --with-delivery --apply-operating-layer "$W/b" >/dev/null 2>&1; ok $? "install.sh exits 0 on a fresh target"
BASE="$W/b/.claude/settings.local.json"
ncmd() { jq '[.hooks[][].hooks[]] | length' "$1"; }
# case NAME JQ-MUTATOR: apply JQ-MUTATOR to the baseline, install over it; sets $CS (result file), $RC (install exit code).
case_run() {
  CD="$W/case-$1"; mkdir -p "$CD/.claude"; jq "$2" "$BASE" >"$CD/.claude/settings.local.json"
  CS="$CD/.claude/settings.local.json"; CB="$(hooksum "$CS")"
  bash "$R/install.sh" --with-delivery --apply-operating-layer "$CD" >/dev/null 2>&1; RC=$?
}
NB="$(ncmd "$BASE")"

# (1) partial overlap: a group holds one shipped script plus the user's own hook; only the missing hooks are added.
case_run partial '.hooks["PreToolUse"] |= map(if .matcher == "Agent|Task" then .hooks = [.hooks[0], {"type":"command","command":"echo mine"}] else . end)'
[ "$RC" = 0 ] && jq -e '[.hooks.PreToolUse[].hooks[] | select(.command == "echo mine")] | length == 1' "$CS" >/dev/null; ok $? "partial overlap: user hook kept once"
[ "$(ncmd "$CS")" = "$((NB + 1))" ] && [ "$(pairs "$CS")" = 0 ]; ok $? "partial overlap: only the 2 missing hooks added (no re-add of the whole group)"
cp "$CS" "$CD/once.json"; bash "$R/install.sh" --with-delivery --apply-operating-layer "$CD" >/dev/null 2>&1
[ "$(hooksum "$CS")" = "$(hooksum "$CD/once.json")" ]; ok $? "partial overlap: second run changes nothing"

# (2) a group with no command hook is deduped too (was appended on every run).
python3 - "$R/.claude/skills/agentic-delivery/templates/operating-layer.settings.json" <<'PY'
import json, sys
p = sys.argv[1]; d = json.load(open(p))
d["hooks"]["Stop"].append({"hooks": [{"type": "prompt", "prompt": "dedupe-probe"}]})
json.dump(d, open(p, "w"))
PY
CD="$W/case-nocmd"; mkdir -p "$CD/.claude"; echo '{}' >"$CD/.claude/settings.local.json"; CS="$CD/.claude/settings.local.json"
bash "$R/install.sh" --with-delivery --apply-operating-layer "$CD" >/dev/null 2>&1
bash "$R/install.sh" --with-delivery --apply-operating-layer "$CD" >/dev/null 2>&1
[ "$(jq '[.hooks.Stop[].hooks[] | select(.prompt == "dedupe-probe")] | length' "$CS")" = 1 ]; ok $? "no-command group: present once after two installs"
cp "$ROOT/.claude/skills/agentic-delivery/templates/operating-layer.settings.json" "$R/.claude/skills/agentic-delivery/templates/"

# (3) differing matcher: not the same hook, the template copy is added.
case_run matcher '.hooks.Stop |= map(.matcher = "Other")'
[ "$RC" = 0 ] && [ "$(ncmd "$CS")" = "$((NB + $(jq '[.hooks.Stop[].hooks[]] | length' "$BASE")))" ]; ok $? "differing matcher: template hooks added beside"
# (4) absent vs empty matcher are the same matcher.
case_run emptymatcher '.hooks.Stop |= map(.matcher = "")'
[ "$RC" = 0 ] && [ "$(ncmd "$CS")" = "$NB" ]; ok $? "absent vs empty matcher: nothing added"
# (5) absolute vs project-variable path.
case_run abspath '.hooks |= walk(if type == "string" then gsub("\\$CLAUDE_PROJECT_DIR"; "/abs/example/proj") else . end)'
[ "$RC" = 0 ] && [ "$(ncmd "$CS")" = "$NB" ]; ok $? "absolute vs project-variable path: nothing added"
# (6) differing timeout on a Stop hook.
case_run timeout '.hooks.Stop |= map(.hooks |= map(.timeout = 99))'
[ "$RC" = 0 ] && [ "$(ncmd "$CS")" = "$NB" ] && [ "$(hooksum "$CS")" = "$CB" ]; ok $? "differing timeout: kept unchanged, nothing added"
# (7) an existing hook with no command (user's own) neither crashes the merge nor is dropped.
case_run userprompt '.hooks.Stop += [{"hooks":[{"type":"prompt","prompt":"mine"}]}]'
[ "$RC" = 0 ] && jq -e '[.hooks.Stop[].hooks[] | select(.prompt == "mine")] | length == 1' "$CS" >/dev/null && [ "$(ncmd "$CS")" = "$((NB + 1))" ]; ok $? "existing no-command hook kept, nothing else added"

# (8) selfcheck skips malformed hook shapes instead of crashing.
printf '%s' '{"hooks":{"PreToolUse":[{"hooks":"nope"},{"hooks":["str",{"command":5}]},7],"UserPromptSubmit":[{"hooks":"nope"},{"hooks":["str"]}],"SubagentStart":[{"hooks":["str"]}],"SubagentStop":[{"hooks":"nope"},7],"Stop":[{"hooks":["str",{"command":5}]},{"hooks":[{"command":"x"}]}]}}' >"$W/odd.json"
python3 "$SC/operating_selfcheck.py" --settings "$W/odd.json" --project "$W/a" >"$W/odd.out" 2>"$W/odd.err"; ! grep -q Traceback "$W/odd.err"; ok $? "selfcheck: non-dict hook / non-list hooks skipped, no traceback"
echo "Tests: $((n - fail))/$n"
exit $((fail > 0))
