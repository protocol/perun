#!/usr/bin/env bash
# Regression tests for ops-script edge cases: clean_finished (spaces in paths, missing lsof, archive name
# collision), land_train (failed merge exits non-zero), prefile_check (invalid banlist regex fails closed),
# pipe_mask_guard (test-runner pipes).
# Plain bash; prints PASS/FAIL lines and "N passed, M failed"; exits non-zero on any failure. Writes only under $WORK.
set -uo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SC="$ROOT/.claude/skills/agentic-delivery/scripts"
WORK="$(cd "$(mktemp -d "${TMPDIR:-/tmp}/dcr-test-ops.XXXXXX")" && pwd -P)"
trap 'rm -rf "$WORK"' EXIT
export GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL=/dev/null
pass=0 fail=0
ok() { if [ "$1" -eq 0 ]; then echo "PASS  $2"; pass=$((pass + 1)); else echo "FAIL  $2"; fail=$((fail + 1)); fi; }
R="$WORK/clone"
g() { git -C "$R" -c user.email=t@example.com -c user.name=T "$@"; }
git init -q --bare "$WORK/origin.git" -b main; git clone -q "$WORK/origin.git" "$R" 2>/dev/null
g commit -q --allow-empty -m base; g push -q origin HEAD:main; B=$(g rev-parse HEAD)

# --- clean_finished: gh stub reports every PR MERGED at the branch head ---
mkdir -p "$WORK/bin" "$WORK/wts"
cat >"$WORK/bin/gh" <<'EOF'
#!/usr/bin/env bash
wt=$(git worktree list --porcelain | awk -v b="refs/heads/$3" '/^worktree /{w=substr($0,10)} $0 == "branch " b {print w}')
echo "MERGED $(git -C "$wt" rev-parse HEAD)"
EOF
chmod +x "$WORK/bin/gh"
mkdir -p "$WORK/wts/sp ace"
g worktree add -q -b sp "$WORK/wts/sp ace/w s" "$B"
out=$(cd "$R" && ROOT="$WORK/wts" GH="$WORK/bin/gh" ARCHIVE_DIR="$WORK/ar" bash "$SC/clean_finished.sh" 2>&1)
[ ! -d "$WORK/wts/sp ace/w s" ] && grep -q "removed=1" <<<"$out"; ok $? "clean_finished: a worktree path with spaces is removed"

mkdir -p "$WORK/wts/x" "$WORK/wts/y"
g worktree add -q -b cx "$WORK/wts/x/same" "$B"; g worktree add -q -b cy "$WORK/wts/y/same" "$B"
echo one >"$WORK/wts/x/same/a"; echo two >"$WORK/wts/y/same/b"
git -C "$WORK/wts/x/same" add a; git -C "$WORK/wts/y/same" add b
(cd "$R" && ROOT="$WORK/wts" GH="$WORK/bin/gh" ARCHIVE_DIR="$WORK/ar" bash "$SC/clean_finished.sh" >/dev/null 2>&1)
grep -qs '^+one' "$WORK"/ar/*.patch && grep -qs '^+two' "$WORK"/ar/*.patch; ok $? "clean_finished: same-named dirty worktrees keep separate archives"

g worktree add -q -b lz "$WORK/wts/lz" "$B"
mkdir -p "$WORK/nolsof"
for t in git awk grep head cat mkdir basename rm ps bash env dirname sed cut tr sort; do ln -sf "$(command -v $t)" "$WORK/nolsof/$t"; done
(cd "$R" && ROOT="$WORK/wts" GH="$WORK/bin/gh" PATH="$WORK/nolsof" bash "$SC/clean_finished.sh" >/dev/null 2>&1); rc=$?
[ $rc -eq 2 ] && [ -d "$WORK/wts/lz" ]; ok $? "clean_finished: missing lsof fails closed (exit 2, nothing removed)"
g worktree remove --force "$WORK/wts/lz"

# --- land_train: a failing merge command must not exit 0 ---
for n in 1 2; do g checkout -q -b "pr$n" "$B"; echo "$n" >"$R/f$n"; g add "f$n"; g commit -q -m "pr $n"; done
g checkout -q --detach "$B"
for n in 1 2; do g merge -q --no-ff -m "merge-train: #$n" "pr$n"; done
U=$(g rev-parse HEAD)
cat >"$WORK/bin/gh2" <<EOF
#!/usr/bin/env bash
cd "$R"
case "\$1 \$2" in
 "pr view") case "\$7" in .headRefOid) git rev-parse pr\$3;; .baseRefName) echo main;; .isDraft) echo false;; .mergeable) echo MERGEABLE;; .headRefName) echo pr\$3;; esac;;
 "pr diff") echo changelog.d/x.md;;
esac
EOF
chmod +x "$WORK/bin/gh2"
out=$(cd "$R" && UNION_DIRS="$R" GH="$WORK/bin/gh2" LAND_CMD='echo nope; exit 1' bash "$SC/land_train.sh" "$B" "$U" 2>&1); rc=$?
[ $rc -eq 1 ] && grep -q "FAILED rc=1: nope" <<<"$out"; ok $? "land_train: failing merge command exits 1 and prints FAILED"
(cd "$R" && UNION_DIRS="$R" GH="$WORK/bin/gh2" LAND_CMD='echo merged' bash "$SC/land_train.sh" "$B" "$U" >/dev/null 2>&1); ok $? "land_train: all merges succeed -> exit 0"

# --- prefile_check: an invalid banlist regex refuses instead of passing silently ---
PF="$ROOT/.claude/skills/contribution/scripts/prefile_check.sh"
mkdir "$WORK/pf"; printf '[unclosed\n' >"$WORK/pf/.banlist.txt"; printf 'title' >"$WORK/pf/t"; printf 'plain body' >"$WORK/pf/b"
BANLIST_DIR="$WORK/pf" bash "$PF" "$WORK/pf/t" "$WORK/pf/b" >/dev/null 2>&1; [ $? -eq 1 ]; ok $? "prefile_check: invalid banlist regex fails closed"
printf 'AKIA[0-9A-Z]{16}\n' >"$WORK/pf/.banlist.txt"
BANLIST_DIR="$WORK/pf" bash "$PF" "$WORK/pf/t" "$WORK/pf/b" >/dev/null 2>&1; ok $? "prefile_check: valid banlist and clean text passes"

# --- pipe_mask_guard: test-runner pipes and |& are flagged ---
pmg() { printf '{"tool_name":"Bash","tool_input":{"command":"%s"}}' "$1" | python3 "$SC/pipe_mask_guard.py" | grep -q additionalContext; }
pmg 'pytest -q | tail' && pmg 'make ci |& tail' && pmg 'pnpm run lint | head' && pmg 'npm test 2>&1 | tee out.log' && ! pmg 'ls | grep foo' && ! pmg 'set -o pipefail; pytest | tail'  # bash4-ok: quoted fixture text, not shell syntax
ok $? "pipe_mask_guard: pytest/make/lint/tee pipes flagged; ls|grep and pipefail pass"
# #2533: literal corpus; FIRE blocks (exit 2 in block mode), QUIET passes (exit 0)
PIPE_MASK_GUARD="$SC/pipe_mask_guard.py" python3 -I - <<'PY'
import json, os, subprocess, sys
FIRE = ["python -m pytest|tail", "npx vitest|tail", "uv run pytest|tail", "sudo -u x pytest|tail", "if c; then pytest|tail; fi",
 "(pytest|tail)", "{ pytest|tail; }", "x=$(pytest|tail)", "cat f | xargs pytest | tail", "head f | npm test | tail",
 'git commit -m "a; b" | tail', "pytest \\\n  -q | tail", 'R="$(make test 2>&1 | tail -5)"', "gh pr merge 5 --squash | tail",
 "pytest |& tail",  # bash4-ok: quoted fixture text, not shell syntax
 "cd x && pytest | tail", "go test ./... | tail", "docker compose run app pytest | tail",
 "git -C /x push gh y 2>&1 | tail -3", "git -c credential.helper= -c 'credential.helper=!gh auth git-credential' push gh x 2>&1 | tail -3",
 "bash scripts/run-ci-tests.sh --affected origin/main | tail -5", "bash .git/hooks/pre-push | tail -3 && git push gh x",
 "python3 - <<'X'\nprint(1)\nX\npytest | tail", "pytest -q 2>&1 |\n  tail -5", 'bash -c "pytest | tail"', "sh -c 'npm test|tail'",
 "timeout 600 bash -lc 'make test 2>&1 | tail -3'", "diff -u test/expected out | head", "cat <<'X' > f && make test | tail\nbody\nX",
 "git merge --no-ff x | tail", "git -C x commit -m y | tail", "git --git-dir=x push | tail", "while true; do make test | tail; done"]
QUIET = ['git commit -m "fix test | tail handling"', "grep -E 'test|tail' f", "python3 - <<'X'\nprint('ci-gates | tail')\nX",
 "cat > f <<'X'\nit's a test | tail\nX", "git merge-base a b | head", "git -C /x merge-base a b | head", "git -C /x log --grep test | head",
 "cat test.log | tail", "sed -n '1,40p' scripts/test-x.sh | head", "xargs grep -l test | head", "xargs -n 1 grep -l test | head",
 "for f in a; do git show x:test.txt | head; done", "set -o pipefail; pytest | tail", "make test; git log | head",
 "wc -l scripts/test-*.sh | tail -1", "bash -c 'echo test | tail'", "cat <<'X' > f\npytest |\nX", "git --no-pager log -5 --grep=test | head",
 "git checkout -b fix/train-gate | tail -1", "timeout 30 grep -rn ci-gates . | head", "if grep -q test f | head; then :; fi"]
FIRE += ['T=$(mktemp -d "$X/a"); cp -R "$W/s" "$T/"; bash "$T/scripts/test-train-gate.sh" 2>&1 | tail -3',
 'R="$(cd x; make test 2>&1 | tail -1)"', 'echo "$(pytest | tail -1)"']
QUIET += ['T=$(mktemp -d "$X/a"); sed -e "s#^Y=.*#Y=\\"$T\\"#" scripts/test-train-gate.sh > "$T/t.sh" 2>&1; ls "$T" | head',
 "N=$(grep -c '' scripts/ci-gates.sh | tail -1)", 'echo "a test" "b" | tail', "printf '%s\\n' 'it''s' | head"]
FIRE += ["git commit -m \"$(cat <<'EOF'\nfix: x\n\nbody\nEOF\n)\" 2>&1 | tail -3", "# it's a note\npytest | tail; echo 'x'"]
QUIET += ["# run pytest | tail later\nls", 'grep -E "$P|test" f | head']
FIRE7 = ['T=$(mktemp -d "$X/a"); sed -e "s#^Y=.*#Y=\\"$T\\"#" scripts/test-train-gate.sh > "$T/t.sh" 2>&1; bash "$T/t.sh" 2>&1 | tail -3']
FIRE += ["python3 scripts/test_audit_sweep.py 2>&1 | tail -3", "python3 -I scripts/comms_lint.py --kind pr --file x.md 2>&1 | tail -2"]
QUIET += ["ls tests/test_data | head", "python3 scripts/latest_report.py | tail"]
FIRE += ["bash -c 'pytest -q' | tail", "bash -lc 'cd x && make test' 2>&1 | tail -3", "timeout 60 bash -c 'npm test' |& tail",  # bash4-ok: quoted fixture text, not shell syntax
 'bash -c "pytest" > o 2>&1 | tail']
QUIET += ["sh -c 'echo test' | tail", "bash -c 'cat test.log' | head"]
FIRE += ["find . -name '*_test.py' -exec pytest {} + | tail", "find . -exec make {} \\; | tail", "find . -execdir pytest {} + | tail",
 "find . -ok make {} \\; | tail", "{ npm test; } | tail", "if make; then :; fi | tail",
 "for f in a b; do pytest $f; done | tail", "while true; do make; break; done | head"]
QUIET += ["find . -name x | head", "find tests -name '*.py' -exec wc -l {} + | tail", "find . -type f -exec grep -l foo {} + | head",
 "{ ls; } | tail", "if true; then echo hi; fi | head", "if grep -q test f; then echo ok; fi | tail"]
def rc(c):
    p = subprocess.run([sys.executable, "-I", os.environ["PIPE_MASK_GUARD"]], input=json.dumps({"tool_input": {"command": c}}),
                       env={**os.environ, "PIPE_MASK_MODE": "block"}, capture_output=True, text=True)
    return p.returncode
bad = [("FIRE", c) for c in FIRE + FIRE7 if rc(c) != 2] + [("QUIET", c) for c in QUIET if rc(c) != 0]
for b in bad:
    print("  pmg corpus miss:", b)
sys.exit(1 if bad else 0)
PY
ok $? "pipe_mask_guard: 53 firing and 37 quiet corpus cases"


printf '\n%d passed, %d failed\n' "$pass" "$fail"
[ "$fail" -eq 0 ]
