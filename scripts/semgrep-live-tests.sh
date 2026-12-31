#!/usr/bin/env bash
# Run every live semgrep rule test: each scripts/test_*.py or test*.sh with the line "# semgrep-live-test", under
# REQUIRE_SEMGREP=1 so a missing semgrep fails instead of skipping. A test that reports a skip (unittest "skipped=N",
# or a line holding the word SKIP) counts as failed, whatever it exits with. Runs them all, prints each log in name order, then
# "FAILED <file>" for each failure, and exits 1; an empty list also exits 1. $1 = directory to search (default: this
# script's own). Writes only a temporary log folder, removed on exit.
# The pool already uses every core, so each semgrep a test starts gets --jobs 1 through a wrapper first on PATH,
# unless it gives a job count itself before --: semgrep exits 2 when the option is repeated.
# ponytail: one worker per online core (4 if unknown); a marked test must not share files with another one.
set -u
dir=${1:-$(dirname "$0")}
files=() failed=()
for f in "$dir"/test[_-]*.py "$dir"/test[_-]*.sh; do
  grep -qx '# semgrep-live-test' "$f" 2>/dev/null && files+=("$f")
done
[ "${#files[@]}" -gt 0 ] || { echo "live semgrep tests: none marked under $dir"; exit 1; }
logs=$(mktemp -d "${TMPDIR:-/tmp}/semgrep-live.XXXXXX") || exit 1
trap 'find "$logs" -depth -delete' EXIT
if real=$(type -P semgrep); then
  mkdir "$logs/bin" && printf '#!/bin/sh\nfor a; do case $a in --) break ;; -j|-j[0-9]*|--jobs|--jobs=*) exec %q "$@" ;; esac; done\ncase ${1-} in scan) shift; exec %q scan --jobs 1 "$@" ;; esac\nexec %q --jobs 1 "$@"\n' "$real" "$real" "$real" >"$logs/bin/semgrep" &&
    chmod +x "$logs/bin/semgrep" && PATH="$logs/bin:$PATH" || exit 1
fi
for i in "${!files[@]}"; do printf '%s\0%s\0' "$i" "${files[$i]}"; done |
  REQUIRE_SEMGREP=1 xargs -0 -n2 -P "$(getconf _NPROCESSORS_ONLN 2>/dev/null || echo 4)" bash -c 'case $2 in *.sh) bash "$2" ;; *) python3 -I "$2" ;; esac >"$0/$1.log" 2>&1
    echo $? >"$0/$1.rc"' "$logs"
for i in "${!files[@]}"; do
  echo "== ${files[$i]}"
  cat "$logs/$i.log"
  # a skip is a failure here: a unittest summary with skipped=N (N > 0), or the word SKIP anywhere in a line
  { [ "$(cat "$logs/$i.rc" 2>/dev/null)" = 0 ] && ! grep -qE '(^|[^A-Za-z0-9_])SKIP|^(OK|FAILED) \(.*skipped=[1-9]' "$logs/$i.log"; } ||
    failed+=("${files[$i]}")
done
echo "live semgrep tests: ${#files[@]} run, ${#failed[@]} failed"
[ "${#failed[@]}" -eq 0 ] && exit 0
printf 'FAILED %s\n' "${failed[@]}"
exit 1
