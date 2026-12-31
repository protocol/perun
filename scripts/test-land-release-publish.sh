#!/usr/bin/env bash
# Test: `land-release.sh publish` (stub gh, fake bare remote under $TMPDIR): no-op when not on main, first run creates
# the release, a re-run updates notes, an existing tag is never moved, release_every batches.
set -uo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
WORK="$(mktemp -d "${TMPDIR:-/tmp}/dcr-test-publish.XXXXXX")"
trap 'rm -rf "$WORK"' EXIT
export LAND_RELEASE_ANY_IDENTITY=1 GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL=/dev/null RELEASE_DATE=2026-01-01
export GIT_AUTHOR_NAME=T GIT_AUTHOR_EMAIL=t@example.com GIT_COMMITTER_NAME=T GIT_COMMITTER_EMAIL=t@example.com
fail=0
ok() { if [ "$1" -eq 0 ]; then echo "PASS  $2"; else echo "FAIL  $2"; fail=1; fi; }
R="$WORK/repo"; mkdir "$R"
g() { git -C "$R" -c user.email=t@example.com -c user.name=T "$@"; }
git init -q --bare -b main "$WORK/origin.git"
rsync -a --exclude=.git --exclude=.claude/worktrees --exclude=changelog.d "$ROOT/" "$R/"
git -C "$R" init -q -b main; g remote add origin "$WORK/origin.git"
g add -A; g commit -q -m base; g push -q origin main
V0=$(cat "$R/.claude/skills/deep-code-review/VERSION"); exp="${V0%%.*}.$(( $(echo "$V0" | cut -d. -f2) + 1)).0"
# stub gh: logs argv; `release view` succeeds only after a create; copies --notes-file content
cat >"$WORK/gh" <<'S'
#!/usr/bin/env bash
echo "$*" >>"$STUB_LOG"
case "$1 $2" in
  "pr list") echo '[]' ;;
  "issue list") printf '7\n9\n' ;;
  "repo view") echo '{"isFork":false}' ;;
  "release view") [ -f "$STUB_LOG.created" ] ;;
  "release create") touch "$STUB_LOG.created"; shift 2; while [ $# -gt 0 ]; do [ "$1" = --notes-file ] && cp "$2" "$STUB_LOG.notes"; shift; done ;;
  "release edit") shift 2; while [ $# -gt 0 ]; do [ "$1" = --notes-file ] && cp "$2" "$STUB_LOG.notes"; shift; done ;;
esac
S
chmod +x "$WORK/gh"; export REPO_URL=https://github.com/acme/example GH="$WORK/gh" STUB_LOG="$WORK/gh.log"
pub() { (cd "$R" && bash scripts/land-release.sh publish 2>&1); }

g checkout -q -b lane main
mkdir "$R/changelog.d"; printf '### Added\n- publish test.\n' >"$R/changelog.d/t.md"; g add -A; g commit -q -m lane
(cd "$R" && bash scripts/land-release.sh) >/dev/null
out=$(pub); rc=$?
[ $rc -eq 0 ] && [ ! -e "$STUB_LOG" ] && [ -z "$(git -C "$WORK/origin.git" tag -l)" ]; ok $? "not on origin/main: no-op, exit 0, no gh call, no tag"
g push -q origin HEAD:main; REL=$(g rev-parse HEAD)
out=$(pub); rc=$?
[ $rc -eq 0 ] && grep -q "^release create v$exp --title Perun v$exp --notes-file .* --verify-tag --latest$" "$STUB_LOG"; ok $? "first publish creates the release with the required flags"
[ "$(git -C "$WORK/origin.git" rev-parse "v$exp^{commit}")" = "$REL" ]; ok $? "annotated tag pushed at the release commit"
grep -q 'publish test' "$STUB_LOG.notes" && grep -q 'Full changelog: https://github.com/acme/example/blob/main/CHANGELOG.md' "$STUB_LOG.notes" && ! grep -q '^## \[' "$STUB_LOG.notes"; ok $? "notes = CHANGELOG section for $exp plus full-changelog link"
out=$(pub); rc=$?
[ $rc -eq 0 ] && grep -q "^release edit v$exp --notes-file" "$STUB_LOG" && [ "$(grep -c '^release create' "$STUB_LOG")" -eq 1 ]; ok $? "re-run updates notes (no second create), exit 0"
# leftover branches: silent at zero, one warning line otherwise, never a failed publish
! grep -q 'open pull request' <<<"$out"; ok $? "no leftover branch: no warning line"
g push -q origin HEAD:refs/heads/leftover
out=$(pub); rc=$?
[ $rc -eq 0 ] && [ "$(grep -c '^warning: 1 branch(es) on origin without an open pull request; list them: ' <<<"$out")" -eq 1 ]; ok $? "leftover branch: one warning line, exit 0"
cp "$WORK/gh" "$WORK/gh-nolist"; sed -i.bak "s/\"pr list\") echo '\[\]'/\"pr list\") exit 1/" "$WORK/gh-nolist"
out=$(GH="$WORK/gh-nolist" pub); rc=$?
[ $rc -eq 0 ] && grep -q '^warning: .*NOT CHECKED' <<<"$out"; ok $? "pull request list fails: NOT CHECKED line, exit 0"
git -C "$WORK/origin.git" update-ref -d refs/heads/leftover
# REMOTE other than origin: the line counts that remote and names a command that lists it
git clone -q --bare "$WORK/origin.git" "$WORK/up.git"; g remote add upstream "$WORK/up.git"
git -C "$WORK/up.git" update-ref refs/heads/only-upstream main
out=$(REMOTE=upstream pub); rc=$?
cmd=$(sed -n 's/^warning: 1 branch(es) on upstream without an open pull request; list them: //p' <<<"$out")
list=$(cd "$R" && GH="$WORK/gh" STUB_LOG="$STUB_LOG" $cmd)
[ $rc -eq 0 ] && [ -n "$cmd" ] && grep -q ' only-upstream  ->' <<<"$list"; ok $? "REMOTE=upstream: the printed command lists upstream's branches"
g remote remove upstream
out=$(pub); rc=$?
[ $rc -eq 0 ] && grep -qx 'land-release publish: open issues without a milestone: 7 9' <<<"$out"; ok $? "publish names open issues without a milestone, exit 0"
cp "$WORK/gh" "$WORK/gh-noissue"; sed -i.bak 's/"issue list") .*;;/"issue list") exit 1 ;;/' "$WORK/gh-noissue"
out=$(GH="$WORK/gh-noissue" pub); rc=$?
[ $rc -eq 0 ] && grep -qx 'land-release publish: issues without a milestone not checked (gh failed)' <<<"$out"; ok $? "issue list fails: not checked line, exit 0"
# gh failure on first run leaves a tag but no release; the re-run completes it
git -C "$WORK/origin.git" tag -d "v$exp" >/dev/null; g tag -d "v$exp" >/dev/null; rm -f "$STUB_LOG" "$STUB_LOG.created"
out=$(GH=false pub); rc=$?
[ $rc -ne 0 ] && [ -n "$(git -C "$WORK/origin.git" tag -l "v$exp")" ]; ok $? "gh failure on first run exits non-zero, tag already pushed"
out=$(pub); rc=$?
[ $rc -eq 0 ] && grep -q "^release create v$exp" "$STUB_LOG"; ok $? "re-run after gh failure creates the release"
# missing CHANGELOG section is refused
git -C "$WORK/origin.git" tag -d "v$exp" >/dev/null; g tag -d "v$exp" >/dev/null; rm -f "$STUB_LOG" "$STUB_LOG.created"
sed -i.bak "s/^## \\[$exp\\]/## [x$exp]/" "$R/CHANGELOG.md"; g commit -qam nosection; g push -q origin HEAD:main
out=$(pub); rc=$?
[ $rc -eq 2 ] && grep -q "no CHANGELOG section for $exp" <<<"$out" && [ ! -e "$STUB_LOG" ]; ok $? "missing CHANGELOG section refused (exit 2), no gh create"
g reset -q --hard HEAD~1; g push -q -f origin HEAD:main 2>/dev/null
# existing tag never moved: remote tag on another commit refuses, tag stays
git -C "$WORK/origin.git" tag -d "v$exp" >/dev/null; git -C "$WORK/origin.git" tag "v$exp" "$(g rev-parse HEAD~1)"
g tag -d "v$exp" >/dev/null
out=$(pub); rc=$?
[ $rc -ne 0 ] && [ "$(git -C "$WORK/origin.git" rev-parse "v$exp")" = "$(g rev-parse HEAD~1)" ]; ok $? "remote tag on another commit is refused and left in place"
# release_every: minor not a multiple of N skips tag and release
git -C "$WORK/origin.git" tag -d "v$exp" >/dev/null; g tag -d "v$exp" >/dev/null 2>&1; rm -f "$STUB_LOG"
mkdir -p "$R/.perun"; echo '{"release_every": 1000000}' >"$R/.perun/policy.json"
out=$(pub); rc=$?
[ $rc -eq 0 ] && grep -q 'release_every=1000000, skipping' <<<"$out" && [ ! -e "$STUB_LOG" ] && [ -z "$(git -C "$WORK/origin.git" tag -l)" ]; ok $? "release_every=N skips non-multiple minors"
echo '{"release_every": 0}' >"$R/.perun/policy.json"
pub >/dev/null; [ $? -ne 0 ]; ok $? "release_every=0 fails closed"
# real misses: a lane with a new row puts the block first in the notes; a broken script never stops a release
rm -f "$R/.perun/policy.json"
# $1 = lane name; lands the staged lane, publishes it, prints the first non-empty line of the notes
land() {
  mkdir -p "$R/changelog.d"; printf '### Added\n- %s.\n' "$1" >"$R/changelog.d/$1.md"; g add -A; g commit -q -m "$1"
  (cd "$R" && bash scripts/land-release.sh) >/dev/null || return 1
  g push -q origin HEAD:main; rm -f "$STUB_LOG.created" "$STUB_LOG.notes"; pub >/dev/null || return 1
  grep -m1 . "$STUB_LOG.notes"
}
g checkout -q -B lane2 main; g reset -q --hard "$(git -C "$WORK/origin.git" rev-parse main)"
printf '999999\tIt is fixed.\ttool.py\tnothing\tscripts/test_tool.py\tmiss\n' >>"$R/docs/real-misses.tsv"
echo x >"$R/.claude/skills/deep-code-review/changed.txt"  # a skill change: the notes also say the hidden cases were not run
first=$(land newrow); rc=$?
[ $rc -eq 0 ] && grep -q '^\*\*Real misses fixed: 1\*\* ' <<<"$first" && grep -q '^\*\*Test on hidden cases: not run for this version\.\*\* ' "$STUB_LOG.notes"; ok $? "a new row: the release lands and the notes start with the block; a skill change adds the not-run line"
printf 'raise SystemExit(1)\n' >"$R/scripts/real_misses.py"
first=$(land broken); rc=$?
[ $rc -eq 0 ] && [ "$first" = '**Real misses fixed: not checked for this version.**' ] && ! grep -q 'hidden cases: not run' "$STUB_LOG.notes"; ok $? "broken script: the release still goes out and says not checked"
# one list per heading: fragments repeat headings and carry internal marker lines; only the release text merges them
row=$(awk -F'\t' '/^[.a-z]/{print $1; exit}' "$R/scripts/size-budgets.tsv")  # the fragment gate wants a real row
frag() { printf "${2//ROW/$row}" >"$R/changelog.d/$1.md"; }
mkdir -p "$R/changelog.d"
frag m1 '### Changed\n- c1.\n  more of c1.\n  - sub of c1.\n\nsize-budget-raise: ROW 1→2 (why)\n'
frag m2 '### Tests\n- t1.\n\n### Added\n- a1:\n\n  ```\n  x\n  ```\n\n```\n### Fixed\nsize-budget-raise: kept in code\n```\n'
frag m3 '### Fixed\n- f1.\n\n### Security\n- s1.\n\n### Read this first\n- r1.\n'
frag m4 'size-budget-raise: ROW 3→4 (why)\nPlain paragraph of a fragment without a heading.\n'
frag m5 '### Added\n- a2.\n\n### Changed\n- c2.\nsize-budget-raise: ROW 5→6 (why)\n\n### Fixed\n- f2.\n'
echo y >"$R/.claude/skills/deep-code-review/changed.txt"  # a skill change: the "not run" line is about the whole release and stays last
land merged >/dev/null; rc=$?
cat >"$WORK/want" <<'W'
**Real misses fixed: not checked for this version.**

### Read this first
- r1.

Plain paragraph of a fragment without a heading.

### Security
- s1.

### Added
- a1:

  ```
  x
  ```

```
### Fixed
size-budget-raise: kept in code
```
- a2.
- merged.

### Changed
- c1.
  more of c1.
  - sub of c1.
- c2.

### Fixed
- f1.
- f2.

### Tests
- t1.

**Test on hidden cases: not run for this version.** Results so far: [Does it work?](https://github.com/protocol/perun/blob/vVER/README.md#does-it-work)

This page covers the versions after PREV, up to VER.

Full changelog: https://github.com/acme/example/blob/main/CHANGELOG.md
W
ver=$(cat "$R/.claude/skills/deep-code-review/VERSION")
sed -i.bak "s/vVER/v$ver/; s/PREV, up to VER/${ver%%.*}.$(( $(echo "$ver" | cut -d. -f2) - 1 )).0, up to $ver/" "$WORK/want"
[ $rc -eq 0 ] && diff "$WORK/want" "$STUB_LOG.notes"; ok $? "release text: one list per heading in fixed order, marker lines gone, nothing else lost"
grep -qF "size-budget-raise: $row 1→2" "$R/CHANGELOG.md" && [ "$(grep -c '^### Added' "$R/CHANGELOG.md")" -gt 1 ]; ok $? "CHANGELOG.md keeps its fragments and marker lines"
pub >/dev/null && cmp -s "$WORK/want" "$STUB_LOG.notes"; ok $? "a second publish gives the same text"
exit $fail
