#!/usr/bin/env bash
# review_checks.sh counts an assert in a test file (B101, S101) and unsorted imports (ruff I001) as hygiene rows: hidden by default, shown with
# --hygiene, and every other row of the same file stays. Stub bandit and ruff on PATH, hermetic.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
RC="$ROOT/.claude/skills/deep-code-review/scripts/review_checks.sh"
T=$(mktemp -d "${TMPDIR:-/tmp}/dcr-test-noise.XXXXXX"); trap 'rm -rf "$T"' EXIT
pass=0 total=0
chk() { total=$((total + 1)); if [ "$1" -eq 0 ]; then pass=$((pass + 1)); echo "PASS  $2"; else echo "FAIL  $2"; fi; }
g() { git -c user.email=t@example.com -c user.name=t "$@"; }
mkdir "$T/bin" "$T/r"
cat >"$T/bin/bandit" <<'STUB'
#!/bin/sh
cat <<'J'
{"results":[{"filename":"./tests/test_a.py","line_number":1,"test_id":"B101","issue_text":"stub"},
{"filename":"./tests/test_a.py","line_number":2,"test_id":"B105","issue_text":"stub"},
{"filename":"./app.py","line_number":1,"test_id":"B101","issue_text":"stub"}]}
J
STUB
cat >"$T/bin/ruff" <<'STUB'
#!/bin/sh
case "$*" in *json*) echo '[]'; exit 0 ;; esac
for f; do :; done
printf '%s:1:1: I001 [*] Import block is un-sorted or un-formatted\n%s:2:1: F401 unused\n' "$f" "$f"
exit 1
STUB
chmod +x "$T/bin/bandit" "$T/bin/ruff"; export PATH="$T/bin:$PATH"
cd "$T/r"; g init -q .; g commit -q --allow-empty -m base; g branch -f base
mkdir tests; printf 'x = 1\ny = 2\n' >app.py; cp app.py tests/test_a.py; g add -A; g commit -q -m change
rows() { REVIEW_SEMGREP_REGISTRY=0 bash "$RC" --base base "$@" 2>"$T/err" | python3 -c 'import json,sys; print(" ".join(sorted("%s:%s:%s" % (r["tool"], r["file"], r["rule"]) for r in json.load(sys.stdin) if r["tool"] in ("bandit", "ruff"))))' || true; }
out=$(rows)
want="bandit:app.py:B101 bandit:tests/test_a.py:B105 ruff:app.py:F401 ruff:tests/test_a.py:F401"
r=0; [ "$out" = "$want" ] || r=1; chk $r "test assert and import order hidden, the rest stays (got: $out)"
r=0; grep -q 'hygiene: 3 rows hidden' "$T/err" || r=1; chk $r "the hidden rows are counted"
out=$(rows --hygiene)
r=0; [[ $out == *"bandit:tests/test_a.py:B101"* && $out == *"ruff:app.py:I001"* ]] || r=1; chk $r "--hygiene shows them"
echo "Tests: $pass/$total"; [ "$pass" = "$total" ]
