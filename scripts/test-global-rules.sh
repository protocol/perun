#!/usr/bin/env bash
# Tests for the mandatory owner rules: reply_cap.py and decision_gate.py selftests, the handback_cap.py narration nudge,
# the operating-layer wiring, and `install.sh --global-rules` merging into a throwaway HOME (idempotent, user hooks kept).
# Offline. Prints PASS/FAIL per case and a final "Tests: P/N"; exits non-zero on any failure.
set -uo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SC="$ROOT/.claude/skills/agentic-delivery/scripts"
TPL="$ROOT/.claude/skills/agentic-delivery/templates"
WORK="$(mktemp -d "${TMPDIR:-/tmp}/dcr-test-global-rules.XXXXXX")"
trap 'rm -rf "$WORK"' EXIT
unset CLAUDE_CONFIG_DIR  # install.sh writes into it: never the machine's real one
pass=0 total=0
ok() { total=$((total + 1)); if [ "$1" -eq 0 ]; then pass=$((pass + 1)); echo "PASS  $2"; else echo "FAIL  $2"; fi; }

python3 "$SC/reply_cap.py" --selftest >/dev/null 2>&1; ok $? "reply_cap --selftest"
python3 "$SC/decision_gate.py" --selftest >/dev/null 2>&1; ok $? "decision_gate --selftest"
python3 "$SC/handback_cap.py" --selftest 2>/dev/null | grep -q '^PASS  narration-nudge-fires-over-limit'; ok $? "handback_cap narration nudge case passes"

op="$TPL/operating-layer.settings.json"
jq -e '[.hooks.Stop[].hooks[].command] | any(contains("reply_cap.py"))' "$op" >/dev/null; ok $? "operating layer: reply_cap on Stop"
jq -e '[.hooks.UserPromptSubmit[].hooks[].command] | any(contains("reply_cap.py"))' "$op" >/dev/null; ok $? "operating layer: reply_cap on UserPromptSubmit"
jq -e '.hooks.PreToolUse[] | select(.matcher == "AskUserQuestion|ExitPlanMode") | .hooks[].command | contains("decision_gate.py")' "$op" >/dev/null; ok $? "operating layer: decision_gate gates AskUserQuestion|ExitPlanMode"
jq -e '[.hooks.Stop[].hooks[].command] | any(contains("decision_gate.py"))' "$op" >/dev/null; ok $? "operating layer: decision_gate on Stop"
jq -e '[.hooks.PreToolUse[].hooks[].command | select(contains("decision_gate.py") or contains("reply_cap.py"))] | all(contains("|| true") | not)' "$op" >/dev/null; ok $? "operating layer: blocking hooks are not masked by || true"

H="$WORK/home"; mkdir -p "$H/.claude"
printf '%s\n' '{"model":"sonnet","hooks":{"Stop":[{"hooks":[{"type":"command","command":"echo mine"}]}]}}' > "$H/.claude/settings.json"
HOME="$H" bash "$ROOT/install.sh" --global-rules >/dev/null 2>&1; ok $? "install --global-rules exits 0"
S="$H/.claude/settings.json"
jq -e '.model == "sonnet" and ([.hooks.Stop[].hooks[].command] | any(. == "echo mine"))' "$S" >/dev/null; ok $? "existing settings and user hooks kept"
jq -e '[.hooks.Stop[].hooks[].command] | any(contains("reply_cap.py"))' "$S" >/dev/null; ok $? "Stop reply_cap merged"
jq -e '[.hooks.UserPromptSubmit[].hooks[].command] | any(contains("reply_cap.py"))' "$S" >/dev/null; ok $? "UserPromptSubmit reply_cap merged"
jq -e '[.hooks.Stop[].hooks[].command] | any(contains("decision_gate.py"))' "$S" >/dev/null; ok $? "Stop decision_gate merged"
jq -e '.hooks.PreToolUse[0].matcher == "AskUserQuestion|ExitPlanMode"' "$S" >/dev/null; ok $? "PreToolUse decision_gate merged"
jq -e '(.hooks.SubagentStart | length) == 1 and (.hooks.SubagentStop | length) == 1' "$S" >/dev/null; ok $? "subagent hooks merged"
R="$H/.claude/perun-rules"; miss=0
for f in reply_cap decision_gate handback_cap subagent_start_inject lane_liveness; do [ -f "$R/$f.py" ] || miss=1; done
[ "$miss" -eq 0 ]; ok $? "all scripts (incl. lane_liveness) copied to ~/.claude/perun-rules"
# RUN the installed copies from the temp HOME, as the hooks will (a missing sibling module would crash here)
err="$(cd "$WORK" && printf '{"hook_event_name":"SubagentStop","agent_id":"t1","agent_type":"general-purpose","cwd":"%s","last_assistant_message":"done | abc | next"}' "$WORK" | HOME="$H" python3 "$R/handback_cap.py" 2>&1 >/dev/null)"; rc=$?
[ "$rc" -eq 0 ] && ! printf '%s' "$err" | grep -q 'ModuleNotFoundError\|Traceback'; ok $? "installed handback_cap.py runs: exit 0, no import crash"
(cd "$R" && python3 -c 'import lane_liveness, handback_cap' 2>/dev/null); ok $? "installed handback_cap + lane_liveness import together"
HOME="$H" python3 "$R/reply_cap.py" </dev/null >/dev/null 2>&1; ok $? "installed reply_cap.py runs on empty stdin"
printf '{"hook_event_name":"SubagentStart"}' | HOME="$H" python3 "$R/subagent_start_inject.py" >/dev/null 2>&1; ok $? "installed subagent_start_inject.py runs"
printf '%s' 'garbage' | HOME="$H" python3 "$R/decision_gate.py" stop >/dev/null 2>&1; ok $? "installed decision_gate.py stop: garbage stdin fails open"
printf '{"tool_name":"AskUserQuestion"}' | (cd "$WORK" && HOME="$H" python3 "$R/decision_gate.py" 2>"$WORK/gate.err"); [ $? -eq 2 ] && grep -q "$WORK/.perun/decisions/decision.md" "$WORK/gate.err"; ok $? "installed decision_gate.py: blocks and names the exact project-local record path"
mkdir -p "$WORK/.perun/decisions"; printf 'evil_twin: PASS_TO_USER x\ncouncil: PASS_TO_USER y\n' > "$WORK/.perun/decisions/decision.md"
printf '{"tool_name":"AskUserQuestion"}' | (cd "$WORK" && HOME="$H" python3 "$R/decision_gate.py" >/dev/null 2>&1); ok $? "installed decision_gate.py: allows with a project-local record"
before="$(jq -S . "$S")"; nbak="$(ls "$H/.claude" | grep -c 'settings.json.bak')"
HOME="$H" bash "$ROOT/install.sh" --global-rules >/dev/null 2>&1
[ "$(jq -S . "$S")" = "$before" ] && [ "$(ls "$H/.claude" | grep -c 'settings.json.bak')" = "$nbak" ]; ok $? "second run: settings unchanged, no extra backup"
printf '%s\n' '{"hooks":{"Stop":[{"hooks":[{"type":"command","command":"python3 /x/reply_cap.py"}]}]}}' > "$S"
HOME="$H" bash "$ROOT/install.sh" --global-rules >/dev/null 2>&1
jq -e '[.hooks.Stop[].hooks[].command | select(contains("reply_cap.py"))] | length == 1' "$S" >/dev/null; ok $? "an existing reply_cap hook is not duplicated"
# 0-byte settings.json is treated as {}; a symlinked settings.json is written through, link kept
: > "$S"; HOME="$H" bash "$ROOT/install.sh" --global-rules >/dev/null 2>&1; rc=$?
[ "$rc" -eq 0 ] && jq -e '.hooks.Stop | length >= 2' "$S" >/dev/null; ok $? "0-byte settings.json is treated as {} and merged"
mkdir -p "$WORK/real"; printf '{"model":"opus"}\n' > "$WORK/real/settings.json"; rm -f "$S"; ln -s "$WORK/real/settings.json" "$S"
HOME="$H" bash "$ROOT/install.sh" --global-rules >/dev/null 2>&1
[ -L "$S" ] && jq -e '.model == "opus" and (.hooks.Stop | length >= 2)' "$WORK/real/settings.json" >/dev/null; ok $? "symlinked settings.json: link kept, target merged"
rm -f "$S"
printf 'not json' > "$S"
HOME="$H" bash "$ROOT/install.sh" --global-rules >/dev/null 2>&1; rc=$?
[ "$rc" -ne 0 ] && [ "$(cat "$S")" = "not json" ]; ok $? "unparseable settings: fails, file untouched"

# --global-guards: three hooks that run from the home install, in any project
G="$WORK/guards"; GS="$G/.claude/settings.json"; GH="$G/.claude/skills/agentic-delivery/scripts"; mkdir -p "$GH"
printf '{"model":"sonnet","hooks":{"PreToolUse":[{"matcher":"Bash","hooks":[{"type":"command","command":"echo mine"}]}]}}\n' > "$GS"; mine="$(cat "$GS")"
out="$(HOME="$G" bash "$ROOT/install.sh" --global-guards 2>&1)"; [ $? -eq 1 ] && [ "$(cat "$GS")" = "$mine" ] && [[ "$out" == *"--with-delivery ~"* ]]; ok $? "global guards: without a home install refused, settings untouched"
cp "$SC"/{destructive_guard,destructive_guard_core,shell_text,bypass_guard,privacy_guard,comms_guard,rail_log}.py "$GH/"
echo '# older' >> "$GH/bypass_guard.py"
HOME="$G" bash "$ROOT/install.sh" --global-guards >/dev/null 2>&1; [ $? -eq 1 ] && [ "$(cat "$GS")" = "$mine" ]; ok $? "global guards: another version in the home folder is refused"
cp "$SC/bypass_guard.py" "$GH/"
for o in --dry-run --recommend; do HOME="$G" bash "$ROOT/install.sh" "$o" --global-guards --global-rules >/dev/null 2>&1; done
[ "$(cat "$GS")" = "$mine" ] && [ ! -e "$G/.claude/perun-rules" ]; ok $? "global guards and rules: --dry-run and --recommend write nothing"
HOME="$G" bash "$ROOT/install.sh" --global-guards --global-rules >/dev/null 2>&1; ok $? "global guards and rules together: exit 0"
jq -e '.model == "sonnet" and ([.hooks.PreToolUse[].hooks[].command] | (map(select(endswith("for every project"))) | length == 3) and any(. == "echo mine"))' "$GS" >/dev/null; ok $? "global guards: three hooks added, the user's own kept"
[ "$(cat "$GS".bak.* | head -1)" = "$mine" ]; ok $? "global guards: the oldest backup is the user's file"
before="$(cat "$GS")"; HOME="$G" bash "$ROOT/install.sh" --global-guards >/dev/null 2>&1; [ "$(cat "$GS")" = "$before" ]; ok $? "global guards: a second run changes nothing"
# run the three lines as the host does, in a project without Perun; the commands are only text
mkdir -p "$WORK/shop"
# the call is a here-string: a hook may end without reading it, and a pipe would then turn pipefail red
hooks() { local c j rc=0; j=$(jq -cn --arg c "$1" --arg d "$WORK/shop" '{tool_name:"Bash",cwd:$d,tool_input:{command:$c}}'); while IFS= read -r c; do (cd "$WORK/shop" && HOME="$G" CLAUDE_PROJECT_DIR="$WORK/shop" sh -c "$c" >/dev/null 2>&1) <<<"$j" || rc=$?; done < <(jq -r '.hooks.PreToolUse[].hooks[].command | select(endswith("for every project"))' "$GS"); return $rc; }
hooks 'git commit --no-verify -m x'; [ $? -eq 2 ]; ok $? "global guards: a skipped git hook is refused in a project without Perun"
hooks 'rm -rf ~'; [ $? -eq 2 ]; ok $? "global guards: a deletion of the home folder is refused there"
hooks 'git add src/approvals/index.ts && npm test' && [ -z "$(ls -A "$WORK/shop")" ]; ok $? "global guards: everyday work passes and nothing is written into the project"
git -C "$WORK/shop" init -q; echo 'Acme Capital' > "$WORK/shop/.banlist.txt"; hooks 'gh issue comment 1 --body "Call Acme Capital today"'; [ $? -eq 2 ]; ok $? "global guards: a GitHub text on the project's banlist is refused"
CC="$WORK/cc"; HOME="$G" CLAUDE_CONFIG_DIR="$CC" bash "$ROOT/install.sh" --global-guards >/dev/null 2>&1; jq -e '.hooks.PreToolUse | length == 3' "$CC/settings.json" >/dev/null; ok $? "global guards: with CLAUDE_CONFIG_DIR they go to the settings that Claude Code reads"
printf '{ broken' > "$CC/settings.json"; ! HOME="$G" CLAUDE_CONFIG_DIR="$CC" bash "$ROOT/install.sh" --global-guards >/dev/null 2>&1 && [ "$(cat "$CC/settings.json")" = "{ broken" ]; ok $? "global guards: a settings file that is not JSON is left as it is"
# undo: an edited guard file that stays would refuse every command, and the next home install would switch the three hooks on again
U="$WORK/undo"; US="$U/.claude/settings.json"; mkdir -p "$U/.claude"; un() { HOME="$U" python3 "$ROOT/scripts/perun_uninstall.py" "$U" "$@" 2>&1; }
printf '{"model":"opus","hooks":{"PreToolUse":[{"matcher":"Bash","hooks":[{"type":"command","command":"echo \\u017c"}]}]}}\n' > "$US"; chmod 600 "$US"; want="$(jq -S . "$US")"
HOME="$U" DCR_NO_PROBE=1 bash "$ROOT/install.sh" --with-delivery "$U" >/dev/null 2>&1; HOME="$U" bash "$ROOT/install.sh" --global-guards >/dev/null 2>&1; n="$(grep -c 'for every project"$' "$US")"
echo '# my note' >> "$U/.claude/skills/agentic-delivery/scripts/destructive_guard.py"
mv "$US" "$WORK/dot.json"; ln -s "$WORK/dot.json" "$US"; [[ "$n" = 3 && "$(un)" == *'settings.json: kept: symlink in path'* ]]; ok $? "global guards: the uninstaller leaves a linked settings file alone and says so"
mv "$WORK/dot.json" "$US"; un --apply >/dev/null; [ "$n" = 3 ] && [ "$(jq -S . "$US")" = "$want" ] && [[ "$(ls -l "$US")" == -rw-------* ]]; ok $? "global guards: the uninstaller takes the three hooks out, keeps the user's own and the file mode"
OW="$WORK/own"; mkdir -p "$OW"; printf '{"hooks":{"PreToolUse":[{"matcher":"Bash","hooks":[{"type":"command","command":"python3 \\"$CLAUDE_PROJECT_DIR/destructive_guard.py\\""}]}]}}\n' > "$OW/settings.json"
HOME="$G" CLAUDE_CONFIG_DIR="$OW" bash "$ROOT/install.sh" --global-guards >/dev/null 2>&1; jq -e '[.hooks.PreToolUse[].hooks[].command | select(endswith("for every project"))] | length == 3' "$OW/settings.json" >/dev/null; ok $? "global guards: a user line for one project does not replace the guard for every project"
jq -r '.hooks.PreToolUse[].hooks[].command | select(contains("bypass_guard"))' "$GS" > "$WORK/bp"
said="$(jq -cn '{tool_name:"Bash",tool_input:{command:"git commit --no-verify -m x"}}' | HOME="$G" sh "$WORK/bp" 2>&1)"; [[ "$said" == *"Perun guards for every project. An agent must not switch them off."*"$G/.claude/settings.json"* ]]; ok $? "global guards: a refusal says where it comes from, and only the person is told how to switch it off"
D="$WORK/doc"; mkdir -p "$D/.claude"; cp -R "$G/.claude/skills" "$D/.claude/"; HOME="$D" bash "$ROOT/install.sh" --global-guards >/dev/null 2>&1
[[ "$(HOME="$D" DCR_NO_PROBE=1 python3 "$ROOT/scripts/perun_doctor.py" "$D" 2>/dev/null)" == *"OK    hook files exist"* ]]; ok $? "global guards: the doctor finds every file that the three hooks name"
printf ' \n' > "$CC/settings.json"; HOME="$G" CLAUDE_CONFIG_DIR="$CC" bash "$ROOT/install.sh" --global-guards >/dev/null 2>&1; jq -e '.hooks.PreToolUse | length == 3' "$CC/settings.json" >/dev/null; ok $? "global guards: a settings file with only a blank line gets the hooks"
out="$(HOME="$G" CLAUDE_CONFIG_DIR="$CC" bash "$ROOT/install.sh" --global-guards 2>&1)"; [[ "$out" == *"already installed"*"destructive_guard.py (lost files"* && "$out" != *"The backup is"* ]]; ok $? "global guards: a second run speaks of no backup"
# a disk that fills while the settings are written: cat stops after 100 bytes
mkdir -p "$WORK/bin"; printf '#!/bin/sh\ncase "$1" in *perun-gr*) head -c 100 "$1"; exit 1;; esac\nexec /bin/cat "$@"\n' > "$WORK/bin/cat"; chmod +x "$WORK/bin/cat"
printf '%s\n' "$mine" > "$CC/settings.json"; out="$(HOME="$G" CLAUDE_CONFIG_DIR="$CC" PATH="$WORK/bin:$PATH" bash "$ROOT/install.sh" --global-guards 2>&1)"; [ $? -eq 1 ] && [ "$(/bin/cat "$CC/settings.json")" = "$mine" ] && [[ "$out" == *"left unchanged"* && "$(ls "$CC")" != *settings.json.[0-9]* ]]; ok $? "global guards: a write that breaks off leaves the settings whole"
# a project cannot put its own module into the guards: an empty entry in PYTHONPATH is the current folder
echo 'raise SystemExit(1)' > "$WORK/shop/shlex.py"; (export PYTHONPATH=":lib"; hooks 'ls') && ! (export PYTHONPATH=":lib"; hooks 'git commit --no-verify -m x'); ok $? "global guards: PYTHONPATH and a file of the project do not change them"
mv "$GH" "$GH.gone"; hooks 'git commit --no-verify -m x'; ok $? "global guards: without the home install the hooks step aside"

echo "Tests: $pass/$total"
[ "$pass" -eq "$total" ]
