#!/usr/bin/env python3
"""Every bundled Semgrep rule of severity ERROR or WARNING names a CWE.

review_checks.sh rates a finding, and merges it with another scanner's row, from metadata.cwe only; a rule without
one reports unrated. EXEMPT names the rules no single CWE fits; a stale name there fails too. INFO rules are not held
to this. Reads the rule files as text (stdlib only, no semgrep). RULES=<dir> checks another copy. Plain asserts."""
import os
import re
from pathlib import Path

RULES = Path(os.environ.get("RULES") or Path(__file__).resolve().parent.parent / ".claude/skills/deep-code-review/templates/semgrep-taint")
# One field of a third-party response reaching SQL, a path, a URL or a shell: the only common parents (CWE-20, CWE-74)
# are discouraged for mapping by MITRE.
EXEMPT = {"perun.js.unsafe-api-consumption", "perun.py.unsafe-api-consumption"}
ID = r'"CWE-\d+(?:: [^"\n]*)?"'
FORM = re.compile(rf'^    cwe: (?:{ID}|\[{ID}(?:, {ID})*\])$|^  metadata: \{{cwe: CWE-\d+[,}}]', re.M)

rules = {}
for f in sorted(RULES.glob("*.y*ml")):  # semgrep loads .yaml files too
    text = f.read_text(encoding="utf-8")
    blocks = re.split(r"(?m)^(?=- id: )", text)[1:]
    assert len(blocks) == len(re.findall(r"(?m)^[ -]*severity:", text)), f"{f.name}: write each rule as '- id: ...' at the line start, else it is not checked"
    for block in blocks:
        rules[block.split()[2]] = block
assert rules, f"no rules found in {RULES}"
missing = {i for i, b in rules.items() if not re.search(r"(?m)^  severity: INFO$", b) and not FORM.search(b)}  # any other spelling or level (HIGH, "ERROR") needs a CWE
assert not missing - EXEMPT, f"rules above INFO without a readable metadata.cwe: {sorted(missing - EXEMPT)}"
assert not EXEMPT - missing, f"stale EXEMPT names: {sorted(EXEMPT - missing)}"
print(f"OK: {len(rules)} rules, {len(EXEMPT)} exempt")
