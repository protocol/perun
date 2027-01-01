#!/usr/bin/env bash
# run-ci-tests.sh --affected ends by saying how many registered test commands it did not run, with the list in a file. Offline fixture.
set -uo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
W="$(mktemp -d "${TMPDIR:-/tmp}/dcr-notrun.XXXXXX")" || exit 1; trap 'rm -rf "$W"' EXIT
unset GIT_DIR GIT_WORK_TREE GIT_INDEX_FILE GIT_COMMON_DIR BASE_SHA RUN_CI_BASE
export GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL=/dev/null
R="$W/repo"; mkdir -p "$R/scripts/ci-tests.d" "$R/.claude/skills/agentic-delivery/scripts"
cp "$ROOT/scripts/run-ci-tests.sh" "$R/scripts/"
cp "$ROOT/.claude/skills/agentic-delivery/scripts/scrub_env.sh" "$R/.claude/skills/agentic-delivery/scripts/"
echo "exit 0" >"$R/scripts/ci-gates.sh"; echo "# none" >"$R/.banlist.txt"  # stub privacy gate; the runner fails closed without one
printf '# covers foo.txt\n' >"$R/scripts/ci-tests.d/a.sh"; : >"$R/scripts/ci-tests.d/b.sh"; : >"$R/scripts/ci-tests.d/c.sh"
echo 1 >"$R/foo.txt"
git -C "$R" init -q && git -C "$R" add -A && git -C "$R" -c user.email=t@example.com -c user.name=T commit -qm base
pass=0 total=0
ok() { total=$((total + 1)); if [ "$1" -eq 0 ]; then pass=$((pass + 1)); else echo "FAIL  $2: $out"; fi; }
run() { out="$(cd "$R" && bash scripts/run-ci-tests.sh --affected HEAD 2>&1)"; }

echo 2 >"$R/foo.txt"; run
[ "$(tail -1 <<<"$out")" = "run-ci-tests: ran 1 of 3 registered test commands; left out: 2 (no changed file reaches them, or a red gate stopped the run; list: .git/perun-left-out.txt)" ]; ok $? "the last line names run, registered and left out"
[ "$(cat "$R/.git/perun-left-out.txt" 2>/dev/null)" = "scripts/ci-tests.d/b.sh
scripts/ci-tests.d/c.sh" ]; ok $? "the list names the two"
printf '# covers foo.txt\nexit 3\n' >"$R/scripts/ci-tests.d/a.sh"; run
grep -q '^run-ci-tests: FAIL scripts/ci-tests.d/a.sh' <<<"$(tail -1 <<<"$out")"; ok $? "a red test is still the last line"
printf '# covers foo.txt\n' >"$R/scripts/ci-tests.d/a.sh"; echo '# covers foo.txt' >"$R/scripts/ci-tests.d/b.sh"; echo '# covers foo.txt' >"$R/scripts/ci-tests.d/c.sh"; run
! grep -q 'registered test commands' <<<"$out"; ok $? "nothing left out: no line"
echo "Tests: $pass/$total"
[ "$pass" -eq "$total" ]
