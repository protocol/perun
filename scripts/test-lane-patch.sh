#!/usr/bin/env bash
# Red-then-green for #2540: a lane patch cut by two-dot diff against a moved ref
# reverses work merged meanwhile; the pinned-base cut does not; lane_patch.py check
# refuses the first. Patches live outside the fixture worktree (see lane_patch.py).
set -uo pipefail
LP="${LP:-$(cd "$(dirname "$0")/.." && pwd)/.claude/skills/agentic-delivery/scripts/lane_patch.py}"
T="$(mktemp -d "${TMPDIR:-/tmp}/lanepatch.XXXXXX")" || exit 1; O="$T/out"; mkdir "$O"
trap 'cd /; rm -r -- "$T"' EXIT
pass=0; total=0
g() { git -c user.name=t -c user.email=t@example.com "$@"; }
chk() { python3 "$LP" check "$@" 2>&1; }
t() { total=$((total+1)); if "${@:2}" >/dev/null 2>&1; then pass=$((pass+1)); else echo "FAIL $1"; fi; }
no() { ! "$@"; }
rf() { local o; o=$("$@" 2>&1) && return 1; grep -q "LANE_PATCH REFUSE" <<<"$o"; }   # nonzero exit AND the refusal marker
fx() { rm -rf "${T:?}/r"; mkdir "$T/r" || exit 1; cd "$T/r" || exit 1; g init -q -b main; }   # fixed path under $T, fresh per case
cm() { g add -A; g commit -qm "$1"; }

# 1 issue fixture: lane adds n.txt, main merges an unrelated line
fx; printf 'a\n' > a.txt; printf 'x\n' > b.txt; cm base; BASE=$(python3 "$LP" base)
g checkout -q -b lane; printf 'a\nlane\n' > a.txt; cm lane
g checkout -q main; printf 'x\nmerged\n' > b.txt; cm up; g checkout -q lane; printf 'new\n' > n.txt
python3 "$LP" cut "$BASE" > "$O/pin.patch"; git diff --binary main > "$O/two.patch"
t twodot-has-reverse grep -q '^-merged' "$O/two.patch"
t pinned-no-reverse no grep -q merged "$O/pin.patch"
t cut-exact-files test "$(grep '^diff --git' "$O/pin.patch")" = "$(printf 'diff --git a/a.txt b/a.txt\ndiff --git a/n.txt b/n.txt')"
t check-pinned-ok chk "$O/pin.patch" "$BASE" main
t check-twodot-refused rf chk "$O/two.patch" "$BASE" main
t twodot-names-moved-ref grep -q 'moved ref' <(chk "$O/two.patch" "$BASE" main)
t scope-enforced rf chk "$O/pin.patch" "$BASE" main --scope a.txt
t scope-new-file-ok chk "$O/pin.patch" "$BASE" main --scope a.txt --scope n.txt
t scope-no-value-fails no chk "$O/pin.patch" "$BASE" main --scope
t bad-base-refused test "$(chk "$O/pin.patch" deadbeef main | grep -c REFUSE)" = 1
t patch-outside-worktree test -z "$(git status --short | grep patch)"

# 2 upstream deletes a line; two-dot re-adds it
fx; printf 'x\ny\n' > b.txt; printf 'a\n' > a.txt; cm base; BASE=$(git rev-parse HEAD)
g checkout -q -b lane; printf 'a\nl\n' > a.txt; cm lane; g checkout -q main; printf 'x\n' > b.txt; cm del; g checkout -q lane
git diff --binary main > "$O/p"; t deleted-line-readded-refused rf chk "$O/p" "$BASE" main

# 3 upstream deletes a file / adds a file / renames
fx; printf 'a\n' > a.txt; printf 'k\n' > gone.txt; printf 'r\n' > r1.txt; cm base; BASE=$(git rev-parse HEAD)
g checkout -q -b lane; printf 'a\nl\n' > a.txt; cm lane; g checkout -q main; g rm -q gone.txt; g mv r1.txt r2.txt; printf 'n\n' > added.txt; cm up; g checkout -q lane
git diff --binary main > "$O/p"; t upstream-delete-rename-add-reversed-refused rf chk "$O/p" "$BASE" main
g checkout -q main; g checkout -q -b lane2 "$BASE"; g mv r1.txt r3.txt; g add -A
git diff --binary --cached "$BASE" > "$O/mv.patch"
t rename-new-side-only-out-of-scope rf chk "$O/mv.patch" "$BASE" main --scope r3.txt
t rename-both-sides-ok chk "$O/mv.patch" "$BASE" main --scope r3.txt --scope r1.txt

fx; printf 'a\n' > a.txt; printf 'k\n' > gone.txt; printf 'r\n' > r1.txt; cm base; BASE=$(git rev-parse HEAD)
g checkout -q -b lane; printf 'a\nl\n' > a.txt; cm lane; g checkout -q main; g rm -q gone.txt; cm del; g checkout -q lane
git diff --binary main > "$O/p"; t deleted-file-restored-refused rf chk "$O/p" "$BASE" main
g checkout -q main; g mv r1.txt r2.txt; cm mv; g checkout -q lane
git diff --binary main > "$O/p"; t renamed-file-reversed-refused rf chk "$O/p" "$BASE" main

# 4 binary reversal
fx; printf '\0\1\2' > f.bin; printf 'a\n' > a.txt; cm base; BASE=$(git rev-parse HEAD)
g checkout -q -b lane; printf 'a\nl\n' > a.txt; cm lane; g checkout -q main; printf '\0\1\3\4' > f.bin; cm bin; g checkout -q lane
git diff --binary main > "$O/p"; t binary-reversal-refused rf chk "$O/p" "$BASE" main

# 5 path with a space
fx; printf 'a\n' > 'a b.txt'; cm base; BASE=$(git rev-parse HEAD); printf 'a\nl\n' > 'a b.txt'
python3 "$LP" cut "$BASE" > "$O/p"; t space-path-in-scope-ok chk "$O/p" "$BASE" HEAD --scope 'a b.txt'
t space-path-out-of-scope rf chk "$O/p" "$BASE" HEAD --scope other

# 6 common line: lane removes "}", upstream adds "}" elsewhere in the file
fx; printf 'x\n}\ny\n' > f.txt; cm base; BASE=$(git rev-parse HEAD)
g checkout -q -b lane; printf 'x\ny\n' > f.txt; cm lane; git diff "$BASE" > "$O/p"; g checkout -q main
printf 'x\n}\ny\n}\n' > f.txt; cm add; t common-line-clean-patch-ok chk "$O/p" "$BASE" main

# 7 check run from a subdirectory must still see a reversal in a root file; empty patch refused
fx; mkdir sub; printf 'x\ny\n' > b.txt; printf 's\n' > sub/s.txt; cm base; BASE=$(git rev-parse HEAD)
g checkout -q -b lane; printf 'x\ny\nl\n' > b.txt; cm lane; g checkout -q main; printf 'x\n' > b.txt; cm del; g checkout -q lane
git diff --binary main > "$O/p"; t subdir-reversal-refused rf bash -c 'cd sub && python3 "$1" check "$2" "$3" main' _ "$LP" "$O/p" "$BASE"
printf 'x\ny\nroot\n' > b.txt; cm root; BASE2=$(git rev-parse HEAD); printf 'x\ny\nroot\nmore\n' > b.txt
python3 "$LP" cut "$BASE2" > "$O/root.patch"; t subdir-scope-sees-root rf bash -c 'cd sub && python3 "$1" check "$2" "$3" HEAD --scope sub' _ "$LP" "$O/root.patch" "$BASE2"
: > "$O/empty.patch"; t empty-patch-refused rf chk "$O/empty.patch" "$BASE" main

# 8 byte fidelity, sha-only BASE, bogus REF
fx; printf 'a\n' > a.txt; cm base; BASE=$(git rev-parse HEAD)
printf 'a\nok\n' > a.txt; python3 "$LP" cut "$BASE" > "$O/ok.patch"; git checkout -q a.txt
printf 'c1\r\nc2\r\nlone\rcr\n' > crlf.txt; printf 'caf\xe9\n' > l1.txt
python3 "$LP" cut "$BASE" > "$O/b.patch"; rc=$?; t latin1-cut-exits-0 test "$rc" = 0
t crlf-patch-checks-ok chk "$O/b.patch" "$BASE" HEAD
cp crlf.txt "$O/crlf.orig"; rm crlf.txt l1.txt; git read-tree "$BASE"; git apply --index "$O/b.patch" 2>/dev/null || git apply "$O/b.patch"
t crlf-new-file-byte-identical cmp -s crlf.txt "$O/crlf.orig"
t ref-name-base-refused rf chk "$O/ok.patch" main HEAD
t chk-ok-patch-ok chk "$O/ok.patch" "$BASE" HEAD
t cut-ref-name-base-refused rf python3 "$LP" cut main
t bogus-ref-refused rf chk "$O/ok.patch" "$BASE" no-such-ref

echo "lane_patch: $pass/$total ok"
[ "$pass" = "$total" ]
