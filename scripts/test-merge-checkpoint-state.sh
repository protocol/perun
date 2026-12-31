#!/usr/bin/env bash
# Tests: merge_checkpoint.sh shows saved steps only for the state it saved, and never advises staging
# everything. Throwaway repositories only.
set -uo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
CP="$ROOT/.claude/skills/agentic-delivery/scripts/merge_checkpoint.sh"
WORK="$(mktemp -d "${TMPDIR:-/tmp}/dcr-test-mcs.XXXXXX")"
trap 'rm -rf "$WORK"' EXIT
export GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1
export GIT_AUTHOR_NAME=t GIT_AUTHOR_EMAIL=t@example.com GIT_COMMITTER_NAME=t GIT_COMMITTER_EMAIL=t@example.com
pass=0 fail=0
ok() { if [ "$1" -eq 0 ]; then pass=$((pass+1)); echo "PASS $2"; else fail=$((fail+1)); echo "FAIL $2"; fi; }

# Two branches change one file each, the base branch changes both lines; merge the first, resolve, save.
setup() {
  R="$WORK/$1"; git init -q "$R"; cd "$R" || exit 1
  mkdir sub; echo base >first; echo base >second; echo base >draft; git add .; git commit -qm base
  git checkout -qb one; echo one >first; git commit -qam one
  git checkout -q -; git checkout -qb two; echo two >second; git commit -qam two
  git checkout -q -; echo main >first; echo main >second; git commit -qam main
  git merge one >/dev/null 2>&1
  echo resolved >first
  bash "$CP" save >/dev/null
}
status() { bash "$CP" status; }
# A record of another state: says so, names the save command, repeats none of the old steps.
refused() {
  local st; st=$(status)
  grep -q "another state" <<<"$st" && grep -q "merge_checkpoint.sh save" <<<"$st" &&
    ! grep -qE "resolved \[|git add|git commit" <<<"$st"
  ok $? "$1"
}

setup same
st=$(status); grep -q "resolved \[first\]" <<<"$st"; ok $? "unchanged conflict still shows its record"
[ "$(cd sub && status)" = "$st" ]; ok $? "unchanged conflict shows the same from a subdirectory"
echo note >note; echo edit >draft
st=$(status)
grep -q "resolved \[first\]" <<<"$st" && ! grep -qE "add -A|add \.|add all" <<<"$st"
ok $? "unrelated draft and note: advice does not stage everything"

setup next
git add first; git commit -qm merged
grep -q stale <<<"$(status)"; ok $? "finished merge reads as stale"
git merge two >/dev/null 2>&1
refused "a different merge does not get the old record"

setup markers; git checkout -q -m -- first; refused "restored markers"
setup edited; echo again >first; refused "resolution edited again"
setup staged; git add first; refused "file staged"
bash "$CP" save >/dev/null
st=$(status); grep -q "git diff --cached" <<<"$st" && ! grep -qE "git add" <<<"$st"
ok $? "all staged: advice is to review the index, not to stage"
setup head; git update-ref HEAD "$(git commit-tree -p HEAD -m moved 'HEAD^{tree}')"; refused "first parent moved"
setup twin; git merge --abort; git merge "$(git commit-tree -p one~1 -m twin 'one^{tree}')" >/dev/null 2>&1
echo resolved >first; refused "second parent differs, all else the same"
setup entry; printf '100644 %s 3\tfirst\n' "$(git rev-parse HEAD:draft)" | git update-index --index-info
refused "index entry of the conflicted file differs"
setup old; printf 'MERGE_HEAD=x\nresolved=first\nnext=git add -A\n' >.git/perun-merge-state; refused "record without a state"

setup sub2; cd sub || exit 1; git -C .. checkout -q -m -- first; bash "$CP" save >/dev/null
grep -q "unresolved \[first\]" <<<"$(status)"; ok $? "save from a subdirectory reads the conflicted file"

# The session brief gives status three seconds, so its git calls must not grow with the number of conflicted files.
mkdir "$WORK/bin"; printf '#!/bin/sh\necho x >>"%s"\nexec "%s" "$@"\n' "$WORK/calls" "$(command -v git)" >"$WORK/bin/git"
chmod +x "$WORK/bin/git"
git_calls() { : >"$WORK/calls"; PATH="$WORK/bin:$PATH" status >/dev/null; wc -l <"$WORK/calls"; }
setup few; few=$(git_calls)
setup many; git merge --abort
git checkout -q one; for i in 1 2 3 4 5; do echo one >"c $i"; done; ln -s one link; git add .; git commit -qm more
git checkout -q -; for i in 1 2 3 4 5; do echo main >"c $i"; done; ln -s main link; git add .; git commit -qm more
git merge one >/dev/null 2>&1; echo resolved >first; bash "$CP" save >/dev/null
many=$(git_calls)
[ "$few" -gt 0 ] && [ "$many" -eq "$few" ]; ok $? "status makes the same number of git calls for one and for seven conflicted files ($few, $many)"
grep -q "resume merge" <<<"$(status)"; ok $? "seven unchanged conflicted files still show their record"
bash "$CP" save >/dev/null; ln -sf other link; refused "conflicted link points elsewhere"
ln -sf draft link; bash "$CP" save >/dev/null; echo more >>draft; grep -q "resume merge" <<<"$(status)"
ok $? "editing the file a conflicted link points to keeps the record"
bash "$CP" save >/dev/null; mv "c 1" "$WORK/c1"; refused "conflicted file with a space in its name is gone"
bash "$CP" save >/dev/null; mv "c 2" "c 1"; refused "the same content under another conflicted name"

echo "pass=$pass fail=$fail"
[ "$fail" -eq 0 ]
