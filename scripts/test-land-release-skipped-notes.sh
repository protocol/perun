#!/usr/bin/env bash
# Test: `land-release.sh publish` adds the "Read this first" and "Security" parts of versions that got no release page
# (between the newest older release tag and this version). Stub gh, bare remote under $TMPDIR, no network.
set -uo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
WORK="$(mktemp -d "${TMPDIR:-/tmp}/dcr-test-skipped.XXXXXX")"
trap 'rm -rf "$WORK"' EXIT
export LAND_RELEASE_ANY_IDENTITY=1 GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL=/dev/null
export GIT_AUTHOR_NAME=T GIT_AUTHOR_EMAIL=t@example.com GIT_COMMITTER_NAME=T GIT_COMMITTER_EMAIL=t@example.com
fail=0
ok() { if [ "$1" -eq 0 ]; then echo "PASS  $2"; else echo "FAIL  $2"; fail=1; fi; }
R="$WORK/repo"; mkdir -p "$R/.claude/skills/deep-code-review" "$R/.claude/skills/agentic-delivery"
g() { git -C "$R" "$@"; }
git init -q --bare -b main "$WORK/origin.git"
cp -R "$ROOT/scripts" "$R/scripts"
cp -R "$ROOT/.claude/skills/agentic-delivery/scripts" "$R/.claude/skills/agentic-delivery/scripts"
echo 1.10.0 >"$R/.claude/skills/deep-code-review/VERSION"
g init -q -b main; g remote add origin "$WORK/origin.git"; g add -A; g commit -q -m base; g push -q origin main
# stub gh: copies the notes of `release create`
cat >"$WORK/gh" <<'S'
#!/usr/bin/env bash
case "$1 $2" in
  "release view") exit 1 ;;
  "release create") while [ $# -gt 0 ]; do [ "$1" = --notes-file ] && cp "$2" "$STUB_NOTES"; shift; done ;;
esac
S
chmod +x "$WORK/gh"; export GH="$WORK/gh" STUB_NOTES="$WORK/notes" REPO_URL=https://github.com/acme/example
LINK='Full changelog: https://github.com/acme/example/blob/main/CHANGELOG.md'
OWN=$'### Added\n- own entry.'
# $1 = CHANGELOG text below the 1.10.0 section, then the release tags on the remote; prints nothing, fills $STUB_NOTES
publish() {
  local below=$1 t; shift
  for t in $(git -C "$WORK/origin.git" tag -l); do git -C "$WORK/origin.git" tag -d "$t" >/dev/null; done
  for t in $(g tag -l); do g tag -d "$t" >/dev/null; done
  for t in "$@"; do g push -q origin "HEAD:refs/tags/$t"; done
  printf '# Changelog\n\n## [1.10.0]\n\n%s\n\n%s\n' "$OWN" "$below" >"$R/CHANGELOG.md"
  g commit -qam case --allow-empty; g add -A; g commit -qm case --allow-empty; g push -q origin main
  rm -f "$STUB_NOTES"; (cd "$R" && bash scripts/land-release.sh publish) >/dev/null 2>&1
}
# $1 = expected part after the own section (may be empty), $2 = name, $3 = newest older release (empty: none)
page() {
  { printf '%s\n' "$OWN"; [ -z "$1" ] || printf '\n%s\n' "$1"
    [ -z "${3:-}" ] || printf '\nThis page covers the versions after %s, up to 1.10.0.\n' "$3"; printf '\n%s\n' "$LINK"; } >"$WORK/want"
  diff "$WORK/want" "$STUB_NOTES"; ok $? "$2"
}
# a new VERSION commit so the tag lands on a commit after the older tags
echo 1.9.0 >"$R/.claude/skills/deep-code-review/VERSION"; g commit -qam older
echo 1.10.0 >"$R/.claude/skills/deep-code-review/VERSION"; g commit -qam this

S9=$'## [1.9.0]\n\n### Added\n- not wanted.\n\n### Read this first\n- Do the thing for nine.\n\n### Security\n- Renew the nine token.\n\nsize-budget-raise: x 1 to 2\n\n**Test on hidden cases: not run for this version.**'
S8=$'## [1.8.0]\n\n### Security\n- Renew the eight token.\n\n### Changed\n- not wanted.'
OLD=$'## [1.7.0]\n\n### Read this first\n- Already on an older page.'
HEAD='### Also from versions without a release page of their own'
P9=$'#### 1.9.0: Read this first\n\n- Do the thing for nine.\n\n#### 1.9.0: Security\n\n- Renew the nine token.'
P8=$'#### 1.8.0: Security\n\n- Renew the eight token.'

publish "$S9"$'\n\n'"$S8"$'\n\n'"$OLD" v1.8.0 v1.7.0
page "$HEAD"$'\n\n'"$P9" "one skipped version with both parts" 1.8.0
publish "$S9"$'\n\n'"$S8"$'\n\n'"$OLD" v1.7.0 v1.6.0
page "$HEAD"$'\n\n'"$P9"$'\n\n'"$P8" "two skipped versions, newest first" 1.7.0
publish $'## [1.9.0]\n\n### Added\n- not wanted.\n\n'"$OLD" v1.8.0
page "" "a skipped version without such a part only adds the covered range" 1.8.0
publish "$S9"
page "" "no older tag (first release): page unchanged"
publish "$S9"$'\n\n'"$S8"$'\n\n'"$OLD" v1.8.0 v1.9.0-rc1 v1.9 vnext v2.0.0
page "$HEAD"$'\n\n'"$P9" "tags that are not a version, or newer, are skipped" 1.8.0
OWN=$'### Read this first\n- If a log shows a sign-in or a token, renew it. Own detail.'
publish $'## [1.9.0]\n\n### Security\n- If a log shows a sign-in or a token, renew it.\n- If a log shows a sign-in or a token, renew it. Until then do not share it.\n\n```\nIf a log shows a sign-in or a token, renew it.\n```' v1.8.0
page "$HEAD"$'\n\n#### 1.9.0: Security\n\n- Until then do not share it.\n\n```\nIf a log shows a sign-in or a token, renew it.\n```' "a sentence already on the page is not printed twice" 1.8.0
OWN=$'### Read this first\nThis release also holds the changes of 1.9.0, which has no release page of its own.\nAn advice changed since 1.8.0.'
publish "$S9"$'\n\n'"$S8"$'\n\n'"$OLD" v1.7.0
page "$HEAD"$'\n\n'"$P8" "a version the page says has no release page gets nothing added; a passing mention does not count" 1.7.0
OWN=$'### Added\n- own entry.'
B9=$'### Read this first\nThis release also holds the changes of 1.8.0, which has no release page of its own. What needs you, from both versions:\n- Renew both tokens.'
publish $'## [1.9.0]\n\n'"$B9"$'\n\n'"$S8"$'\n\n'"$OLD" v1.7.0
page "$HEAD"$'\n\n#### 1.9.0: Read this first\n\n'"${B9#*$'\n'}" "a version that an added part says has no release page gets nothing added" 1.7.0
OWN=$'### Added\n- Unlike 11.9.0 and 1.9.01, this has a release page.'
publish "$S9" v1.8.0
page "$HEAD"$'\n\n'"$P9" "another number that contains the version does not count" 1.8.0
exit $fail
