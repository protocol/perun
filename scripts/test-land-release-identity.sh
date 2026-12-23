#!/usr/bin/env bash
# Test: land-release.sh refuses a non-noreply committer email (land, tag, publish) unless LAND_RELEASE_ANY_IDENTITY=1;
# a noreply identity passes the guard. --regen is never guarded. Guard runs before any git state is touched.
set -uo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
export GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL=/dev/null
unset LAND_RELEASE_ANY_IDENTITY
fail=0
before=$(git -C "$ROOT" status --porcelain)
ok() { if [ "$1" -eq 0 ]; then echo "PASS  $2"; else echo "FAIL  $2"; fail=1; fi; }
run() { # $1 email, rest: args; prints stderr
  GIT_COMMITTER_NAME=T GIT_COMMITTER_EMAIL="$1" GIT_AUTHOR_NAME=T GIT_AUTHOR_EMAIL="$1" REMOTE=nonexistent bash "$ROOT/scripts/land-release.sh" "${@:2}" 2>&1
}
for m in "" tag publish; do
  out=$(run jane@example.com $m); rc=$?
  [ $rc -ne 0 ] && grep -q 'noreply.github.com' <<<"$out" && grep -q 'GIT_COMMITTER_EMAIL' <<<"$out"; ok $? "personal email refused (${m:-land})"
  out=$(run 1+jane@users.noreply.github.com $m)
  ! grep -q 'email must end' <<<"$out"; ok $? "noreply email passes the guard (${m:-land})"
  out=$(LAND_RELEASE_ANY_IDENTITY=1 run jane@example.com $m)
  ! grep -q 'email must end' <<<"$out"; ok $? "override passes the guard (${m:-land})"
done
out=$(GIT_COMMITTER_NAME=T GIT_COMMITTER_EMAIL=1+j@users.noreply.github.com GIT_AUTHOR_NAME=T GIT_AUTHOR_EMAIL=jane@example.com REMOTE=nonexistent bash "$ROOT/scripts/land-release.sh" 2>&1); rc=$?
[ $rc -ne 0 ] && grep -q 'email must end' <<<"$out"; ok $? "personal author with noreply committer refused"
# --regen rewrites tracked files, so it runs in a throwaway clone that holds this checkout's land-release.sh
T=$(mktemp -d "${TMPDIR:-/tmp}/lri.XXXXXX") || exit 1
trap 'find "$T" -depth -delete' EXIT
git clone -q --shared "$ROOT" "$T/r" && cp "$ROOT/scripts/land-release.sh" "$T/r/scripts/" || exit 1
out=$(ROOT="$T/r" run jane@example.com --regen); ! grep -q 'email must end' <<<"$out"; ok $? "--regen is not guarded"
[ "$(git -C "$ROOT" status --porcelain)" = "$before" ]; ok $? "the checkout is left as it was"
[ "$fail" -eq 0 ]
