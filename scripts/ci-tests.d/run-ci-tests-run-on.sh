# A red test does not hide the next one: scripts/run-ci-tests.sh and the two many-command steps of ci.yml run on and name
# every failure in their last lines. Hermetic temp-repo fixtures, offline. Prints PASS/FAIL per case and "Tests: P/N".
set +e  # the runner starts a ci-tests.d file with bash -e; the cases below read $? themselves
set -uo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
WORK="$(mktemp -d "${TMPDIR:-/tmp}/dcr-test-run-on.XXXXXX")" || exit 1
trap 'find "$WORK" -depth -delete' EXIT
unset GIT_DIR GIT_WORK_TREE GIT_INDEX_FILE GIT_COMMON_DIR BASE_SHA RUN_CI_BASE PERUN_TEST_TIMEOUT_S
export GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL=/dev/null GIT_CEILING_DIRECTORIES="$WORK"
pass=0 total=0
ok() { total=$((total + 1)); if [ "$1" -eq 0 ]; then pass=$((pass + 1)); echo "PASS  $2"; else echo "FAIL  $2"; fi; }

# ---- the runner: a fixture repo with the real runner and env scrubber and a stub privacy gate
R="$WORK/repo"
mkdir -p "$R/scripts/ci-tests.d" "$R/.claude/skills/agentic-delivery/scripts" "$R/.claude/skills/deep-code-review/scripts"
cp "$ROOT/scripts/run-ci-tests.sh" "$R/scripts/"
cp "$ROOT/.claude/skills/agentic-delivery/scripts/scrub_env.sh" "$R/.claude/skills/agentic-delivery/scripts/"
echo 'exit 0' >"$R/scripts/ci-gates.sh"; echo '# none' >"$R/.banlist.txt"
printf '%s\n' 'false' >"$R/scripts/ci-tests.d/a.sh"
printf '%s\n' 'echo green-ran' >"$R/scripts/ci-tests.d/b.sh"
printf '%s\n' 'exit 3' >"$R/scripts/ci-tests.d/c.sh"
git -C "$R" init -q && git -C "$R" add -A && git -C "$R" -c user.email=t@example.com -c user.name=T commit -qm base
BASE="$(git -C "$R" rev-parse HEAD)"
run() { OUT="$(cd "$R" && bash scripts/run-ci-tests.sh "$@" 2>&1)"; RC=$?; }
two="run-ci-tests: FAIL scripts/ci-tests.d/a.sh"$'\n'"run-ci-tests: FAIL scripts/ci-tests.d/c.sh"
# last2: the last two lines without the optional "(process limit ...)" suffix
last2() { tail -n 2 <<<"$OUT" | sed 's/ (process limit .*//'; }

run
[ "$RC" -eq 1 ] && [ "$(last2)" = "$two" ] && grep -q '^green-ran' <<<"$OUT"
ok $? "full run: the green test after a red one runs, the last lines name both red tests, exit 1"

# --affected: the suites' own change selects them; three stub whole-tree gates, red, green, red
for f in a b c; do echo "# edited" >>"$R/scripts/ci-tests.d/$f.sh"; done
run --affected "$BASE"
[ "$RC" -eq 1 ] && [ "$(last2)" = "$two" ] && grep -q '^green-ran' <<<"$OUT"
ok $? "--affected: red suites do not stop the other suites"

printf '%s\n' 'exit 1' >"$R/scripts/test-mktemp-tmpdir.sh"
printf '%s\n' 'print("gate-two-ran")' >"$R/scripts/check_section_pointers.py"
printf '%s\n' 'raise SystemExit(1)' >"$R/.claude/skills/deep-code-review/scripts/derived_numbers.py"
run --affected "$BASE"
[ "$RC" -eq 1 ] && grep -q '^gate-two-ran' <<<"$OUT" && ! grep -q -e '^== scripts/ci-tests.d/' -e '^green-ran' <<<"$OUT" &&
  [ "$(last2)" = "run-ci-tests: FAIL scripts/test-mktemp-tmpdir.sh"$'\n'"run-ci-tests: FAIL .claude/skills/deep-code-review/scripts/derived_numbers.py" ]
ok $? "--affected: a red whole-tree gate lets the other gates run, names each red one and starts no suite"

# ---- the two CI steps: their own head and foot around red, green, red commands, under bash -e as CI runs them
cmd='^(python3|bash) [A-Za-z0-9_./-]+( --?[A-Za-z0-9_-]+)*$'
for name in 'Shipped script self-tests' 'Live eval harness and review scorer tests (offline)'; do
  # awk-v-ok: n is one step name of this list, a single line
  body="$(awk -v n="      - name: $name" '$0 == n { f = 1; getline; next } f && !/^          / { exit } f { print substr($0, 11) }' "$ROOT/.github/workflows/ci.yml")"
  first="$(grep -nE "$cmd" <<<"$body" | head -n 1 | cut -d: -f1)"; last="$(grep -nE "$cmd" <<<"$body" | tail -n 1 | cut -d: -f1)"
  [ -n "$first" ] && ! grep -vE -e "$cmd" -e '^(#.*)?$' -e '^set [-+]e' -e '^trap - ERR; ' <<<"$body"
  ok $? "$name: every command line is a plain one (no pipe or && that could hide a red one)"
  for mid in 'false|true|bash -c "exit 7"' 'true|true|true'; do
    IFS='|' read -r one two_ three <<<"$mid"
    # awk-v-ok: f is one line number
    { awk -v f="$first" 'NR < f' <<<"$body"; printf '%s\n' "$one" "$two_" "$three"; tail -n "+$((last + 1))" <<<"$body"; } >"$WORK/step.sh"
    OUT="$(GITHUB_STEP_SUMMARY="$WORK/summary" bash -e "$WORK/step.sh" 2>&1)"; RC=$?
    if [ "$one" = true ]; then
      [ "$RC" -eq 0 ] && [ -z "$OUT" ]; ok $? "$name: all green commands exit 0"
    else
      [ "$RC" -eq 1 ] && [ "$(tail -n 2 <<<"$OUT")" = 'FAILED false'$'\n''FAILED bash -c "exit 7"' ]
      ok $? "$name: two red commands around a green one are both named last, exit 1"
    fi
  done
  # awk-v-ok: f is one line number
  { awk -v f="$first" 'NR < f' <<<"$body"; printf '%s\n' 'false' 'grep -qx "FAILED false" "$LOG"'; tail -n "+$((last + 1))" <<<"$body"; } >"$WORK/step.sh"
  LOG="$WORK/log" GITHUB_STEP_SUMMARY="$WORK/summary" bash -e "$WORK/step.sh" >"$WORK/log" 2>&1
  grep -qx 'FAILED false' "$WORK/log" && ! grep -q '^FAILED grep' "$WORK/log"
  ok $? "$name: a red command is named at once, before the next command starts"
done

echo "Tests: $pass/$total"
[ "$pass" -eq "$total" ]
