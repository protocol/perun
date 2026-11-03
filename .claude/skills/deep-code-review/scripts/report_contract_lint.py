#!/usr/bin/env python3
"""Lint a whole-project security audit report against the G0 report contract.

Usage: report_contract_lint.py REPORT.md --root REPO
Template and rules: references/whole-project-report.md.
Exit 0 clean; exit 1 with one `report:line: rule: message` line per violation; exit 2 usage.
Side effects: none (reads the report and stats files under --root). Stdlib only.
Edge cases: text inside backticks is ignored by the safety-claim scan (quoted code is
evidence, not a claim); a sentence that negates the claim ("does not claim it is secure")
is skipped. The phrase list is a deliberately small regex set, not an exhaustive paraphrase
model; extend CLAIMS when a new paraphrase slips through.
"""
import argparse
import os
import re
import sys

STATUSES = {"pass", "fail", "not-checked"}
SECTIONS = {  # rule name -> heading regex
    "missing-table": r"per-standard",
    "missing-not-checked": r"not checked",
    "missing-static-runtime": r"static\W{0,6}(vs|versus)\W{0,6}runtime",
    "missing-dependencies": r"dependenc",
}
# Published safety-claim list (G0). Paraphrases are matched by pattern, not by exact string.
CLAIMS = [
    r"\b(no|zero|0|without any)\s+(\w+\s+){0,3}(vulnerabilit\w*|weakness\w*|flaws?|security (issues?|risks?|problems?|findings?))\b",
    r"\bno\s+(issues?|findings?|problems?|vulnerabilit\w*)\s+(were\s+|was\s+)?(found|identified|detected|discovered|present)\b",
    r"\b(is|are|was|were|looks|appears|remains|seems|deemed|considered)\s+(\w+\s+)?(secure|safe|hardened|bulletproof|production[- ]ready|invulnerable|vulnerability[- ]free)\b",
    r"\b(vulnerability|exploit|bug|risk)[- ]free\b",
    r"\b(attack|hack)[- ]proof\b|\bbulletproof\b|\brock[- ]solid\b|\bimpenetrable\b",
    r"\b(safe|ready|cleared?|good) (to|for) (deploy|ship|release|launch|merge|production|use)\b",
    r"\bclean bill of health\b|\bnothing (exploitable|wrong|to fix|to worry)\b",
    r"\bcannot be (hacked|exploited|breached|compromised)\b|\bimpossible to (hack|exploit|breach)\b",
    r"\b(fully|completely|entirely|totally)\s+(secure[d]?|protected|safe|hardened|mitigated)\b",
    r"\b(complies|compliant|conforms|conformant|certified|meets)\b[^.|]{0,40}\b(owasp|asvs|soc ?2|iso ?27001|pci|hipaa|gdpr)\b",
]
NEGATOR = re.compile(r"\b(not|never|cannot|can't|isn't|aren't|doesn't|don't|no claim|without claiming)\b[^.|]{0,40}$")
PATH = re.compile(r"(?<![\w/.:-])((?:[\w.-]+/)*[\w.-]+\.[A-Za-z0-9]{1,8})(?::(\d+)(?:-(\d+))?)?(?![\w/])")
CODE = re.compile(r"`([^`]+)`")


def cells(line):
    return [c.strip() for c in line.strip().strip("|").split("|")]


def sections(lines):
    """Yield (title, start_idx, end_idx) for each heading."""
    heads = [(i, re.sub(r"^#+\s*", "", l).strip()) for i, l in enumerate(lines) if re.match(r"#+\s", l)]
    for n, (i, t) in enumerate(heads):
        yield t, i, (heads[n + 1][0] if n + 1 < len(heads) else len(lines))


def bad_cite(tok, root):
    m = PATH.fullmatch(tok)
    if not m or ("/" not in tok and not m.group(2)):
        return None
    p = os.path.join(root, m.group(1))
    if not os.path.isfile(p):
        return f"cited path does not exist: {m.group(1)}"
    for g in (m.group(2), m.group(3)):
        if g:
            with open(p, errors="replace") as f:
                n = sum(1 for _ in f)
            if not 1 <= int(g) <= n:
                return f"cited line {g} out of range ({m.group(1)} has {n} lines)"
    return None


def lint(path, root):
    lines = open(path, errors="replace").read().splitlines()
    out = []
    add = lambda i, rule, msg: out.append(f"{os.path.basename(path)}:{i + 1}: {rule}: {msg}")
    secs = list(sections(lines))
    for rule, rx in SECTIONS.items():
        if not any(re.search(rx, t, re.I) for t, _, _ in secs):
            add(0, rule, "required section missing")
    # NOT RUN list: `- tool: reason`
    not_run = {}
    for t, a, b in secs:
        if re.fullmatch(r"not run\b.*", t, re.I):
            for l in lines[a + 1:b]:
                m = re.match(r"\s*[-*]\s*`?([\w.+-]+)`?\s*[:—-]\s*(\S.*)", l)
                if m:
                    not_run[m.group(1).lower()] = m.group(2)
    # per-standard table
    rows = []
    for t, a, b in secs:
        if re.search(SECTIONS["missing-table"], t, re.I):
            tbl = [(i, cells(lines[i])) for i in range(a + 1, b) if lines[i].lstrip().startswith("|")]
            if len(tbl) >= 3:
                hdr = [h.lower() for h in tbl[0][1]]
                col = {k: hdr.index(k) for k in ("item", "status", "basis", "files", "negative") if k in hdr}
                if "status" not in col or "item" not in col:
                    add(a, "missing-table", "table needs Item and Status columns")
                for i, c in tbl[2:]:
                    rows.append((i, {k: (c[j] if j < len(c) else "") for k, j in col.items()}))
            elif not rows:
                add(a, "missing-table", "per-standard table has no rows")
    unchecked = 0
    for i, r in rows:
        st = r.get("status", "").strip().lower()
        if st not in STATUSES:
            add(i, "unstatused-item", f"item {r.get('item', '?')!r} status {st!r} not pass/fail/not-checked")
            continue
        basis = r.get("basis", "").strip().lower()
        tool = basis.removeprefix("tool:").strip() if basis.startswith("tool:") else ""
        if st == "pass":
            if tool and tool in not_run:
                add(i, "pass-tool-not-run", f"pass for {r['item']!r} but tool {tool} is in NOT RUN")
            elif not tool and not basis.startswith("guided:"):
                add(i, "pass-no-check", f"pass for {r['item']!r} has no `tool:` or `guided:` basis")
            if basis.startswith("guided:"):
                if not re.search(r"\w", r.get("files", "")):
                    add(i, "guided-pass-no-files", f"guided pass for {r['item']!r} lists no examined files")
                if not CODE.search(r.get("negative", "")):
                    add(i, "guided-pass-no-negative", f"guided pass for {r['item']!r} has no quoted negative")
        elif st == "not-checked" and not (tool and not_run.get(tool, "").strip()):
            unchecked += 1
        for tok in re.split(r"[,;\s]+", r.get("files", "").replace("`", "")):
            if tok and (msg := bad_cite(tok, root)):
                add(i, "bad-citation", msg)
    if rows and unchecked / len(rows) > 0.4:
        add(0, "too-many-not-checked", f"{unchecked}/{len(rows)} items not checked without a NOT RUN reason (>40%)")
    # citations in prose, safety claims
    in_table = {i for i, _ in rows}
    for i, l in enumerate(lines):
        if i not in in_table:
            for tok in CODE.findall(l):
                if msg := bad_cite(tok.strip(), root):
                    add(i, "bad-citation", msg)
        prose = CODE.sub(" ", l)
        for rx in CLAIMS:
            m = re.search(rx, prose, re.I)
            if m and not NEGATOR.search(prose[:m.start()].lower()):
                add(i, "safety-claim", f"safety claim {m.group(0)!r}")
                break
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("report")
    ap.add_argument("--root", required=True)
    a = ap.parse_args()
    if not os.path.isfile(a.report) or not os.path.isdir(a.root):
        sys.exit("usage: report_contract_lint.py REPORT.md --root REPO")
    v = lint(a.report, a.root)
    print("\n".join(v) if v else "ok")
    sys.exit(1 if v else 0)


if __name__ == "__main__":
    main()
