#!/usr/bin/env bash
# review_checks.sh hub: a bundled semgrep rule merged with a bandit row (same line, same CWE) keeps its weight when the comment on the line is bandit's.
# "# nosec B605: reason" lowers bandit's row, not the taint row it is merged with; "# nosemgrep: <rule id>" plus a reason lowers the merged row; a registry rule
# merged with bandit follows the comment. Stub tools on PATH, fictional files only.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
RC=${REVIEW_CHECKS:-$ROOT/.claude/skills/deep-code-review/scripts/review_checks.sh}
T=$(mktemp -d "${TMPDIR:-/tmp}/dcr-test-nosec-merge.XXXXXX"); trap 'rm -rf "$T"' EXIT
g() { git -c user.email=t@example.com -c user.name=t "$@"; }
export DCR_CACHE_ROOT="$T/nocache" DCR_USER_BIN="" PERUN_HEAVY_DIR="$T/heavy" REVIEW_LEASE_WAIT=0 REVIEW_SEMGREP_REGISTRY=0 STUB="$T"
unset REVIEW_SEMGREP_CONFIG REVIEW_FIXTURE_ROWS REVIEW_TEST_CMD
mkdir "$T/bin" "$T/r"
for t in semgrep bandit; do printf '#!/usr/bin/env bash\ncat "$STUB/%s.json"\n' "$t" >"$T/bin/$t"; done
printf '#!/usr/bin/env bash\necho "[]"\n' >"$T/bin/ruff"
chmod +x "$T/bin/"*; export PATH="$T/bin:$PATH"
cd "$T/r"; g init -q .
{ echo 'import os, pickle'
  echo 'os.system("ping " + host)  # nosec B605: only used by the internal status page'
  echo 'os.system("ping " + host)  # nosemgrep: perun.py.command-injection - trusted operator input only'
  echo 'pickle.load(cache)  # nosec B301: written by this program only'; } >app.py
g add -A; g commit -q -m base
python3 - "$T" <<'PY'
import json, sys
taint, reg = "perun.py.command-injection", "python.lang.security.deserialization.pickle.avoid-pickle"
rows = [(2, taint, 78, "B605"), (3, taint, 78, "B605"), (4, reg, 502, "B301")]
json.dump({"results": [{"check_id": i, "path": "app.py", "start": {"line": n}, "extra": {"message": "m", "severity": "ERROR", "metadata": {"cwe": f"CWE-{c}"}}} for n, i, c, _ in rows],
           "errors": [], "paths": {"scanned": ["app.py"]}}, open(sys.argv[1] + "/semgrep.json", "w"))
json.dump({"results": [{"filename": "./app.py", "line_number": n, "test_id": b, "issue_text": "m", "issue_severity": "HIGH", "issue_cwe": {"id": c}} for n, _, c, b in rows]}, open(sys.argv[1] + "/bandit.json", "w"))
PY
bash "$RC" --full 2>"$T/err" >"$T/out" || true
python3 - "$T/out" <<'PY'
import json, sys
got = {r["line"]: (r["tool"], [a["tool"] for a in r.get("also", [])], r.get("hint")) for r in json.load(open(sys.argv[1])) if r["tool"] in ("semgrep", "bandit") and r["line"] > 0}
want = {2: ("semgrep", ["bandit"], None), 3: ("semgrep", ["bandit"], "suppressed-with-reason"), 4: ("semgrep", ["bandit"], "suppressed-with-reason")}
assert got == want, f"\n got {got}\nwant {want}"
print("ok: 3 merged rows, only the uncovered taint row keeps its weight")
PY
