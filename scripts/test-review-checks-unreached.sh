#!/usr/bin/env bash
# review_checks.sh passes --full to dependency_currency.py for --full only: there one row per unreached host, while --full-history and a diff
# scan keep every file's row. Hermetic: a dead proxy makes every host unreachable and PATH holds no other scanner.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
RC="$ROOT/.claude/skills/deep-code-review/scripts/review_checks.sh"
T=$(mktemp -d "${TMPDIR:-/tmp}/dcr-test-unreached.XXXXXX"); trap 'rm -rf "$T"' EXIT
pass=0 total=0
chk() { total=$((total + 1)); if [ "$1" -eq 0 ]; then pass=$((pass + 1)); echo "PASS  $2"; else echo "FAIL  $2"; fi; }
g() { git -c user.email=t@example.com -c user.name=t "$@"; }
mkdir "$T/bin" "$T/r"
for t in python3 jq git; do ln -s "$(command -v "$t")" "$T/bin/$t"; done
cd "$T/r"; g init -q .; g commit -q --allow-empty -m base; g branch -f base
for d in a b; do
  mkdir "$d"; printf '{"lockfileVersion":3,"packages":{"node_modules/acme-%s":{"version":"1.0.0"}}}\n' "$d" >"$d/package-lock.json"
done
g add -A; g commit -qm locks
scan() { env PATH="$T/bin:/usr/bin:/bin" HTTPS_PROXY=http://127.0.0.1:0 https_proxy=http://127.0.0.1:0 NO_PROXY= no_proxy= REVIEW_OFFLINE= bash "$RC" --base base "$@" >"$T/out" 2>"$T/err" || true; }
files() { jq -r --arg m "$1" '.. | objects | select(.tool == "dep-currency" and ((.message // "") | contains($m))) | .file' "$T/out" | tr '\n' ' '; }
grouped() { files ': 2 npm packages in 2 files not checked'; }
each() { files 'registry lookup failed'; }
scan --full
[ "$(grouped)" = "a/package-lock.json " ] && [ -z "$(each)" ]; chk $? "--full prints the grouped row only"
for m in --full-history ""; do
  scan $m
  [ -z "$(grouped)" ] && [ "$(each)" = "a/package-lock.json b/package-lock.json " ]
  chk $? "${m:-a diff scan} keeps the row of every file"
done
echo "$pass/$total passed"
[ "$pass" = "$total" ]
