#!/usr/bin/env bash
# The count line of `run-ci-tests.sh --affected` names the commit it compared with, so a quoted count carries its comparison.
set -uo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
R="$(mktemp -d "${TMPDIR:-/tmp}/affected-base.XXXXXX")"
trap 'rm -rf "$R"' EXIT
unset GIT_DIR GIT_WORK_TREE GIT_INDEX_FILE GIT_COMMON_DIR BASE_SHA RUN_CI_BASE
export GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL=/dev/null
mkdir -p "$R/scripts/ci-tests.d"
cp "$ROOT/scripts/run-ci-tests.sh" "$R/scripts/"
printf '%s\n' '# covers foo.txt' >"$R/scripts/ci-tests.d/a.sh"
echo 1 >"$R/foo.txt"
git -C "$R" init -q && git -C "$R" add -A && git -C "$R" -c user.email=t@example.com -c user.name=T commit -qm base
sha="$(git -C "$R" rev-parse --short HEAD)"
pass=0
for want in "0 of 1 tests (no changed files vs $sha; nothing to run)" "1 of 1 tests (selected by: file→test) since $sha"; do
  out="$(cd "$R" && bash scripts/run-ci-tests.sh --list-affected HEAD 2>&1)"
  if grep -qF "affected: $want" <<<"$out"; then pass=$((pass + 1)); else echo "FAIL  want 'affected: $want', got: $out"; fi
  echo 2 >"$R/foo.txt"
done
echo "Tests: $pass/2"
[ "$pass" -eq 2 ]
