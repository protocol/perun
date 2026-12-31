#!/usr/bin/env bash
# review_checks.sh: one row per repeated assert file and per hidden-character line, with every removed row listed in the row that replaces it,
# and security leads printed before style rows. Stub bandit (real output form, with issue_cwe) and ruff on PATH, hermetic, fictional files.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SD="$ROOT/.claude/skills/deep-code-review/scripts"
T=$(mktemp -d "${TMPDIR:-/tmp}/dcr-test-leads.XXXXXX"); trap 'rm -rf "$T"' EXIT
g() { git -c user.email=t@example.com -c user.name=t "$@"; }
mkdir "$T/bin"
cat >"$T/bin/bandit" <<'STUB'
#!/usr/bin/env python3
import os, sys
sys.stdout.write(open(os.environ["STUB_BANDIT_JSON"]).read())
STUB
cat >"$T/bin/ruff" <<'STUB'
#!/usr/bin/env python3
import os, sys
if "S" in sys.argv: sys.stdout.write(open(os.environ["STUB_RUFF_JSON"]).read())
elif "concise" in sys.argv: sys.stdout.write("aaa.py:1:1: F401 `os` imported but unused\n")
STUB
chmod +x "$T/bin/bandit" "$T/bin/ruff"; export PATH="$T/bin:$PATH" STUB_BANDIT_JSON="$T/b.json" STUB_RUFF_JSON="$T/r.json"
mkdir "$T/r"; cd "$T/r"; g init -q .; g commit -q --allow-empty -m base; g branch -f base
mkdir tests; for f in aaa.py zzz.py app.py few.py ruffonly.py four.py tests/test_a.py; do for _ in $(seq 1 12); do echo 'x = 1'; done >"$f"; done
g add -A; g commit -q -m change
python3 - "$T" <<'PY'
import json, sys
t = sys.argv[1]
b = lambda f, r, n: {"filename": f"./{f}", "line_number": n, "test_id": r, "issue_text": "stub", "issue_severity": "LOW", "issue_cwe": {"id": 703}}
s = lambda f, r, n: {"filename": f"./{f}", "location": {"row": n}, "code": r, "message": "stub"}
A = range(1, 7)
bh = [b("tests/test_a.py", "B101", n) for n in A] + [b("app.py", "B101", n) for n in A] + [b("few.py", "B101", 1), b("zzz.py", "B602", 2)] + [b("four.py", "B101", n) for n in range(1, 5)]
rh = [s("tests/test_a.py", "S101", n) for n in A] + [s("app.py", "S101", n) for n in A] + [s("few.py", "S101", 1)] + [s("ruffonly.py", "S101", n) for n in A] + [s("four.py", "S101", n) for n in range(1, 5)]
json.dump({"results": bh}, open(t + "/b.json", "w")); json.dump(rh, open(t + "/r.json", "w"))
PY
run() { REVIEW_SEMGREP_REGISTRY=0 bash "$1/review_checks.sh" --full --hygiene 2>/dev/null || true; }
run "$SD" >"$T/out.json"
REVIEW_FIXTURE_ROWS=all run "$SD" >"$T/all.json"
cp -R "$SD/.." "$T/nosort"; grep -v '^out\.sort(key=lead_rank)' "$SD/review_checks.sh" >"$T/nosort/scripts/review_checks.sh"
run "$T/nosort/scripts" >"$T/nosort.json"
python3 - "$T" "$SD" <<'PY'
import json, os, sys
t, sd = sys.argv[1:]
sys.path.insert(0, sd); sys.dont_write_bytecode = True
import invisible_chars as ic
load = lambda n: json.load(open(f"{t}/{n}.json"))
out, every, nosort = load("out"), load("all"), load("nosort")
ok = []
def chk(c, name): ok.append(bool(c)); print(("PASS  " if c else "FAIL  ") + name)
of = lambda rows, f: [r for r in rows if r["file"] == f and r["tool"] in ("bandit", "ruff-security")]
listed = lambda r: sorted((a["tool"], a["rule"], a["line"]) for a in r.get("also", []) if isinstance(a, dict) and "line" in a)
for f in ("tests/test_a.py", "app.py"):
    rows = of(out, f)
    chk(len(rows) == 1 and rows[0]["rule"] == "B101-summary", f"{f}: tagged bandit asserts and their ruff twins are one row")
    chk(rows and listed(rows[0]) == sorted((tool, rule, n) for tool, rule in (("bandit", "B101"), ("ruff-security", "S101")) for n in range(1, 7)), f"{f}: every removed row is listed")
    chk(rows and rows[0]["message"].startswith("6 B101 hits in this file (showing 3 of 6; REVIEW_FIXTURE_ROWS=all for every row): 1, 2, 3"), f"{f}: summary message unchanged")
rows = of(out, "four.py")
chk(len(rows) == 1 and rows[0]["rule"] == "B101-summary", "four asserts are already one row")
rows = of(out, "ruffonly.py")
chk(len(rows) == 1 and rows[0]["rule"] == "S101-summary" and listed(rows[0]) == [("ruff-security", "S101", n) for n in range(1, 7)], "ruff S101 without bandit is one row that lists every line")
rows = of(out, "few.py")
chk(len(rows) == 1 and rows[0]["rule"] == "B101" and rows[0].get("also") == [{"tool": "ruff-security", "rule": "S101"}], "a file below the limit keeps its row as before")
chk(sorted((r["file"], r["line"]) for r in every if r["rule"] == "B101") == sorted([("few.py", 1)] + [(f, n) for f in ("app.py", "tests/test_a.py") for n in range(1, 7)] + [("four.py", n) for n in range(1, 5)])
    and sum(r["rule"] == "S101" for r in every) == 6, "REVIEW_FIXTURE_ROWS=all prints every row")
key = lambda rows: sorted(json.dumps(r, sort_keys=True) for r in rows)
chk(key(out) == key(nosort), "the sort changes no row and no text")
pos = {(r["file"], r["rule"]): i for i, r in enumerate(out)}
nc = [i for i, r in enumerate(out) if r["rule"] == "not-checked"]
chk(pos[("zzz.py", "B602")] < pos[("app.py", "B101-summary")] and pos[("zzz.py", "B602")] == 0, "a command-injection lead comes first")
chk(pos[("app.py", "B101-summary")] < pos[("tests/test_a.py", "B101-summary")], "a test-path row comes last inside its class")
chk(all(i > pos[("aaa.py", "F401")] for i in nc), "not-checked rows come after style rows")

RLO, LRM, ZWSP, TAG = "\u202e", "\u200e", "\u200b", "\U000e0041"
H = "hidden-unicode"
r = ic.scan_file("a.js", ("a" + LRM * 25 + "\n\nb" + RLO + "\n").encode())
chk(r == [(3, H, "hidden character U+202E at col 2"), (1, H, "25 hidden characters on this line (U+200E), first at col 2")], "25 marks on one line are one row and a later override is listed first")
r = ic.scan_file("a.js", ("ab" + ZWSP + "c" + TAG + ZWSP + LRM + "\n").encode())
chk(r == [(1, H, "4 hidden characters on this line (U+200B, U+E0041, U+200E), first at col 3")], "a grouped row names every code point, the count and the first column")
r = ic.scan_file("a.js", ((LRM + "\n") * 25 + (RLO * 2 + "\n") * 25).encode())
chk(len(r) == 42 and [x[0] for x in r[:20]] == list(range(26, 46)) and r[20][2] == "10 more hidden characters not listed" and r[41][2] == "5 more hidden characters not listed",
    "overrides and other hidden characters have their own limits, and the rest is counted")
chk(ic.scan_file("a.js", ("x" + ZWSP + "\n" + chr(27) * 2).encode()) == [(2, "control-char", "control character U+001B at col 1"), (2, "control-char", "control character U+001B at col 2"), (1, H, "hidden character U+200B at col 2")],
    "single hidden characters and control rows are unchanged")
src = open(f"{sd}/review_checks.sh").read(); ns = {"re": __import__("re")}
exec(src[src.index("\nLEADT = "):src.index("\nout.sort(key=lead_rank)")], ns)
chk([ns["lead_rank"]({"tool": x, "rule": "jsonwebtoken"})[0] for x in ("npm", "pnpm", "pip-audit", "govulncheck")] == [2] * 4, "a package name in a dependency row is not read as a lead word")
import subprocess
name = subprocess.run([sys.executable, "-I", "-B", f"{sd}/invisible_chars.py"], input=f"a{RLO}{ZWSP}.js\n", capture_output=True, text=True, encoding="utf-8").stdout
chk(name.rstrip("\n").split("\t")[1:] == ["0", H, "hidden character in file name U+202E at col 2"], "a file-name row is unchanged")
chk([ns["lead_rank"]({"tool": x, "rule": y})[0] for x, y in (("ownership", "missing-ownership-check"), ("migration-lock", "sql-set-not-null"))] == [1, 2],
    "an ownership row is a lead and a table-lock row is not")
rank = lambda x, y, **k: ns["lead_rank"]({"tool": x, "rule": y, **k})[0]
chk([rank("actionlint", x) for x in ("shellcheck", "pyflakes", "shell-name", "credentials")] == [3, 3, 3, 1], "actionlint style advice is a style row, a hard-coded credential stays a lead")
chk([rank("ruff", x) for x in ("I001", "UP006", "UP035", "E401", "F401")] == [3] * 5 and [rank("shellcheck", "SC2034"), rank("ruff", "B904")] == [3, 2], "the closed style list, and an unlisted rule stays unknown")
chk([rank(x, y) for x, y in (("semgrep", "perun.py.ssti"), ("semgrep", "perun.py.xxe-lxml"), ("semgrep", "perun.rb.yaml-load-params"), ("bandit", "B506"), ("ruff-security", "S506"), ("bandit", "B301"))] == [1] * 6, "injection rules are leads")
chk([rank("trivy", x) for x in ("private-key", "github-pat", "CVE-2024-0001", "DS002")] == [1, 1, 2, 2], "a trivy secret is a lead and its advisory and configuration rows are not")
chk(rank("review-scope", "not-checked") == 0, "a row about the whole run comes first")
chk(rank("sql-policy", "anon-insert-policy") == 1, "a sql-policy row is a lead")
chk([rank("gosec", x) for x in ("G107", "G701", "G710")] == [1] * 3, "gosec request, taint and redirect ids are leads")
for name_, c in (("isolate U+2067", "\u2067"), ("tag U+E0041", TAG), ("variation selector U+E0100", "\U000e0100"), ("embed U+202B", "\u202b")):
    r = ic.scan_file("a.js", ((LRM + "\n") * 25 + "a" + c + "\n").encode())
    chk(r[0][0] == 26, f"{name_} is listed ahead of earlier harmless marks")
page = "".join(f"\u202bline {i}\u202c\n" for i in range(25)) + "".join(f"text {i}\u200f (x)\n" for i in range(25))
files = [f"docs/he/page{i}.md" for i in range(9)] + ["src/pay.js"]
os.makedirs(f"{t}/cap/docs/he"); os.makedirs(f"{t}/cap/src")
for f in files:
    open(f"{t}/cap/{f}", "w", encoding="utf-8").write(page if f.endswith(".md") else f"if (admin{RLO}) {{}}\n")
got = subprocess.run([sys.executable, "-I", "-B", f"{sd}/invisible_chars.py"], cwd=f"{t}/cap", input="\n".join(files), capture_output=True, text=True, encoding="utf-8").stdout
chk("src/pay.js\t1\thidden-unicode\t" in got, "nine right-to-left pages do not push a later override past the run limit")
tagged = lambda rows: [r for r in rows if r["file"] == "app.py" and r["tool"] == "bandit"]
chk(len(tagged(every)) == 6 and all("cwe" in json.dumps(r).lower() and r.get("tools") for r in tagged(every)), "REVIEW_FIXTURE_ROWS=all leaves tagged assert rows to the cross-tool merge")
chk([rank("ruff", x) for x in ("G004", "G101", "G201", "G202")] == [3] * 4 and [rank("gosec", x) for x in ("G101", "G201", "G304")] == [2, 1, 2], "ruff logging style rows are not leads, gosec ids are, but not G101 and G304 (none of 89 rows useful)")
chk(rank("actionlint", "deprecated-commands") == 3 and [rank("ansible-lint", "command-instead-of-" + x) for x in ("module", "shell")] == [3, 3], "advice on old or indirect commands is a style row")
chk([rank(x, y) for x, y in (("bandit", "B101"), ("bandit", "B101-summary"), ("ruff-security", "S101"), ("ruff-security", "S101-summary"), ("pyflakes", "F401"))] == [3] * 5, "assert rows and pyflakes style rows are style rows")
chk([rank("semgrep", x) for x in ("CVE-2024-0001-sql", "GHSA-xxxx-exec")] == [2, 2], "an advisory id is not read as a lead word")
names = "pickle torch-load trust-remote-code prototype-pollution parser-code filename orm-where mass-assignment signature".split()
chk([rank("semgrep", "x." + n) for n in names] == [1] * len(names) and [rank("bandit", "B302"), rank("ruff-security", "S302"), rank("invisible-chars", H)] == [1] * 3, "every lead name ranks as a lead")
chk(ns["lead_rank"]({"tool": "semgrep", "rule": "sql", "hint": "likely-fixture"}) > ns["lead_rank"]({"tool": "semgrep", "rule": "sql"}), "a fixture row goes last inside its class")
chk(ic.scan_file("a.js", ((LRM + "\n") * 10025).encode())[-1][2] == "10000+ more hidden characters not listed", "the count of unlisted characters stops at its cap")
chk([x[0] for x in ic.hidden_hits("a\rb" + ZWSP + "\r\nc" + ZWSP)] == [2, 3], "CR and CRLF line ends count as one line each")
print(f"Tests: {sum(ok)}/{len(ok)}"); sys.exit(0 if all(ok) else 1)
PY
