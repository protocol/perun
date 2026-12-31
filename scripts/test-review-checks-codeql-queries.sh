#!/usr/bin/env bash
# review_checks.sh: REVIEW_CODEQL_QUERIES adds query packs and suites to the language's default queries, offline (--no-download). A spec that
# fails falls back to the default queries with a not-checked row, and a spec that names a path of the reviewed repository is never passed.
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
RC=${REVIEW_CHECKS:-$ROOT/.claude/skills/deep-code-review/scripts/review_checks.sh}
T=$(mktemp -d "${TMPDIR:-/tmp}/cqq.XXXXXX") && [ -n "$T" ] && [ -d "$T" ] || { echo "no temp dir" >&2; exit 1; }
trap 'cd /; rm -r -- "$T"' EXIT; fail=0
ok() { echo "ok - $1"; }; bad() { echo "FAIL - $1"; fail=1; }
export PERUN_HEAVY_DIR="$T/heavy" HUB_LOG="$T/hub.log" DCR_CACHE_ROOT="$T/nocache" DCR_USER_BIN= TMPDIR="$T/tmp" HOME="$T/home"
unset REVIEW_CODEQL REVIEW_CODEQL_QUERIES REVIEW_SEMGREP_CONFIG || true
mkdir -p "$T/repo" "$T/bin" "$T/tmp" "$T/home" && cd "$T/repo"
git init -q . && case "$(git rev-parse --show-toplevel)" in "$(cd "$T" && pwd -P)"/*) ;; *) echo "refusing: repo not under temp dir" >&2; exit 1 ;; esac
G() { git -c user.email=t@example.com -c user.name=t "$@"; }
printf 'x\n' >README.md; G add . && G commit -q -m base && git branch base
printf 'print(1)\n' >a.py; printf 'x=1\n' >b.js; G add . && G commit -q -m code
cat >"$T/bin/codeql" <<'S'
#!/usr/bin/env bash
echo "codeql $*" >>"$HUB_LOG"
case "$*" in *acme/cold-*) echo "pack not found" >&2; exit 2 ;; esac
for a in "$@"; do case $a in --output=*) printf '{"version":"2.1.0","runs":[{"results":[]}]}' >"${a#--output=}" ;; esac; done
exit 0
S
printf '#!/bin/sh\necho %s\n' "'{\"results\":[],\"errors\":[]}'" >"$T/bin/semgrep"
printf '#!/bin/sh\necho %s\n' "'{\"Results\":[]}'" >"$T/bin/trivy"
printf '#!/bin/sh\nexit 0\n' >"$T/bin/gitleaks"; chmod +x "$T/bin/"*
run() { : >"$HUB_LOG"; PATH="$T/bin:$PATH" REVIEW_CODEQL=1 REVIEW_OFFLINE=1 bash "$RC" --base base --only codeql 2>"$T/err" >"$T/out"; }
analyzed() { grep '^codeql database analyze' "$HUB_LOG"; }
run
[ "$(analyzed | wc -l | tr -d ' ')" = 2 ] && ! analyzed | grep -q -- '-queries' && ok "unset: no query spec passed" || bad "unset: $(cat "$HUB_LOG")"
REVIEW_CODEQL_QUERIES='codeql/{lang}-queries:codeql-suites/{lang}-security-extended.qls acme/{lang}-extra' run
analyzed | grep -qF ' codeql/python-queries codeql/python-queries:codeql-suites/python-security-extended.qls acme/python-extra --format=sarifv2.1.0 ' &&
  analyzed | grep -qF ' codeql/javascript-queries codeql/javascript-queries:codeql-suites/javascript-security-extended.qls acme/javascript-extra --format=' &&
  [ "$(analyzed | grep -c -- --no-download)" = 2 ] && ok "set: default pack plus the specs, per language, offline" || bad "set: $(cat "$HUB_LOG")"
REVIEW_CODEQL_QUERIES='acme/cold-{lang}' run
[ "$(analyzed | wc -l | tr -d ' ')" = 4 ] && [ "$(analyzed | grep -vc acme/)" = 2 ] &&
  jq -e '[.[]|select(.tool=="codeql" and .rule=="not-checked" and (.message|test("default queries only")))]|length==2' "$T/out" >/dev/null &&
  ok "cold pack: default queries still run, one not-checked row per language" || bad "cold: $(cat "$HUB_LOG") $(cat "$T/out")"
mkdir -p acme/python-extra
REVIEW_CODEQL_QUERIES='acme/{lang}-extra' run
! analyzed | grep -q 'acme/python-extra' && analyzed | grep -q 'acme/javascript-extra' &&
  jq -e 'any(.[]; .tool=="codeql" and (.message|test("path inside the reviewed repository")))' "$T/out" >/dev/null &&
  ok "a spec that names a repository path is not passed" || bad "shadow: $(cat "$HUB_LOG") $(cat "$T/out")"
[ "$fail" = 0 ]
