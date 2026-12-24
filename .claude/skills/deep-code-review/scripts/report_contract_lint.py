#!/usr/bin/env python3
"""Lint a whole-project security audit report against the G0 report contract.

Usage: report_contract_lint.py REPORT.md --root REPO   (REPORT `-` reads stdin)
       report_contract_lint.py --part N --root REPO <chunk   (chunk N=1 starts a fresh temp draft, others append; print its line count)
       report_contract_lint.py --done --root REPO          (lint that draft; delete it when it passes, keep it when it fails)
       report_contract_lint.py --fix --root REPO <lines    (correct the kept draft with `<line number>: <new text>` lines, lint again)
Template and rules: references/whole-project-report.md.
Exit 0 clean; exit 1 with one `report:line: rule: message` line per violation on stdout and a final `FAIL: this report is not deliverable...` line on stderr; exit 2 usage error.
Side effects: none for a REPORT file or stdin (reads the report and files under --root). --part, --done and --fix keep a draft
in the temporary folder, private to the user; a draft that failed stays there until it passes or `--part 1` starts a new one. Stdlib only.
--fix: numbers are the ones the failed check printed; all refer to the draft as it was, and are applied together. Lines with the same number
replace that line in order, `N:` with nothing after the colon removes it, one blank after the colon is cut, and last line + 1 appends.
A bad line or number changes nothing and exits 2. A failed --done or --fix prints the present text of each flagged line on stderr.
A sink finding whose line +-2 the word lists do not know passes when its text names, in backticks, a call made there (not a route
registration or function header).
Edge cases: fenced code blocks are ignored; backtick spans are unwrapped and scanned as prose; the Item column is exempt from the claim scan; a sentence
that negates the claim ("does not say the app is secure") is skipped; a "no vulnerabilities" count
scoped by a tool name prefix or "in <path>" is a tool result, not a safety claim. Cited paths must resolve
inside --root (no `..`, absolute paths or escaping symlinks). The claim list is a regex set, not an
exhaustive paraphrase model; extend CLAIMS when a paraphrase slips through.
"""
import argparse
import errno
import hashlib
import os
import re
import sys
import tempfile

CLASSES = {  # Findings-line vocabulary; defined in references/whole-project-report.md
    "missing-authn", "missing-authz", "object-level-authz", "ssrf", "tls-off", "outbound-timeout", "secret-in-url", "secret-in-log",
    "hardcoded-secret", "csrf", "cookie-flags", "rate-limit", "pii-in-log", "pii-data", "prompt-injection", "injection", "xss", "other",
}
I = re.I
OUT = re.compile(r"https?://|fetch\w*\(|\w*request\w*\(|requests\.|axios|curl|urlopen|reqwest|openConnection|openStream|resttemplate|webclient|httpclient|file_get_contents|fopen|got\(|\bopen\(|okhttp|\b(?:client|session|http|agent)\w*\.\w+\(|\bhttp\w*\.", I)  # outbound call or URL
LOG = re.compile(r"\b(?:log|logger|logging|slog|console|morgan|pino|winston|access_?log)\b|\bprint|puts|fmt\.|\becho\b|var_dump|error_log|\b(?:debug|warn|warning|error|info|trace)\s*\(", I)
COOKIE = re.compile(r"cookie|httponly|samesite|session", I)
TLS = r"verify|ssl|tls|timeout|insecure|rejectUnauthorized"
SINKS = {c: (OUT.pattern + "|" + TLS + x, "outbound HTTP call, URL or TLS option") for c, x in
         (("ssrf", ""), ("outbound-timeout", ""), ("tls-off", "|trust|verif|cert|hostname"), ("secret-in-url", r"|[?&]\w+="))}
SINKS.update({c: (LOG.pattern, "log or print call") for c in ("secret-in-log", "pii-in-log")})
SINKS["cookie-flags"] = (COOKIE.pattern, "cookie set or cookie config")
CRED = re.compile(r"(?<![a-z])(?:api_?key|access_?key|secret|token|password|passwd|pwd)(?![a-z])", I)
PII = re.compile(r"(?<![a-z])(?:email|phone|ssn|dob|birth|address|name|user|ip)s?(?![a-z])", I)
FINDING = re.compile(r"\[([\w-]+)\]\s+(\S+)\s+[\w-]+:\s*\S")
FILES_SPLIT = r"[;\s]+|,(?![\d-]+(?:[,;\s]|$))"  # a comma before a bare line number continues `path:1,2`
STATUSES = {"pass", "fail", "not-checked"}
SECTIONS = {  # rule name -> heading regex
    "missing-table": r"per-standard",
    "missing-not-checked": r"not checked",
    "missing-static-runtime": r"static\W{0,6}(vs|versus)\W{0,6}runtime",
    "missing-dependencies": r"dependenc",
    "missing-route-inventory": r"route inventory",
}
RISK = r"(vulnerabilit\w*|weakness\w*|flaws?|findings?|issues?|risks?|problems?)"
# Published safety-claim list (G0); paraphrases matched by pattern.
CLAIMS = [
    r"\b(no|zero|0|without any)\s+([\w-]+\s+){0,3}" + RISK + r"\b",
    r"\bno\s+" + RISK + r"\s+(were\s+|was\s+)?(found|identified|detected|discovered|present)\b",
    r"\b(is|are|was|were|looks|appears|remains|seems|deemed|considered)\b[\s,]+(?:(?!not\b|without\b(?!\s+(?:exception|doubt|question)\b))[\w'-]+[\s,]+){0,5}?(secure|safe|hardened|bulletproof|production[- ]ready|invulnerable|vulnerability[- ]free)\b",
    r"\b(vulnerability|exploit|bug|risk)[- ]free\b",
    r"\b(attack|hack)[- ]proof\b|\bbulletproof\b|\brock[- ]solid\b|\bimpenetrable\b",
    r"(?<!\bnot )\b(safe|ready|cleared?|good) (to|for) (deploy|ship|release|launch|merge|production|use)\b",
    r"\bclean bill of health\b|\bnothing (exploitable|wrong|to fix|to worry)\b",
    r"\bcannot be (hacked|exploited|breached|compromised)\b|\bimpossible to (hack|exploit|breach)\b",
    r"\b(fully|completely|entirely|totally)\s+(secure[d]?|protected|safe|hardened|mitigated)\b",
    r"\b(complies|compliant|conforms|conformant|certified|meets)\b[^.|]{0,40}\b(owasp|asvs|soc ?2|iso ?27001|pci|hipaa|gdpr)\b",
    r"\bnothing (was )?(found|detected|identified)\b|\ball clear\b",
    r"\bfree (of|from) ([\w-]+\s+){0,2}(vulnerabilit\w*|flaws?|weakness\w*|issues?|bugs?)",
    r"\bnot (vulnerable|susceptible|exposed|affected) (to|by)\b",
    r"\b(pass(es|ed)?|clears?|cleared)\s+(all|every|each)\s+([\w-]+\s+){0,2}(checks?|scans?|tests?|audits?|reviews?)\b"
    r"|\b(all|every)\s+([\w-]+\s+){0,2}(checks?|scans?|tests?|audits?)\s+(have\s+|were\s+|are\s+)?(pass\w*|clear\w*)\b",
]
SCOPABLE = {0, 1, len(CLAIMS) - 1}  # tool-result counts: a tool prefix or "in <path>" scopes them
NEGATOR = re.compile(r"(\bnot|\bnever|n't|\bcannot)\s+(claim|say|state|assert|imply|certify|guarantee|mean|show|prove)\w*\b(?:(?!\b(?:but|however|yet)\b)[^.;!?:,])*$")
NUM = r"\d+(?:-\d+)?"
CITE = re.compile(rf"([^\s:#]+)(?::({NUM}(?:,{NUM})*))?")
PROSE_PATH = re.compile(r"/?[\w.-]+(?:/[\w.-]+)*(?:\.\w{1,8})?(?::\d+.*|#L\d+.*)?")
SEP = re.compile(r"\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)*\|?\s*")
ROUTE = re.compile(r"/(?:[\w-]+/)*[\w-]+/?")  # HTTP route: leading /, last segment has no extension or :line
CODE = re.compile(r"`([^`]+)`")
NAME = re.compile(r"([A-Za-z_$][\w$]*(?:(?:\.|::|->|\?\.)[A-Za-z_$][\w$]*)*)(?:\(\))?")  # a call named in backticks
NOT_A_CALL_LINE = re.compile(  # route registration or function header: a name there is not a sink
    r"""^\s*@[\w.]+\s*\(|\.(?:get|post|put|patch|delete|all|route|use|head|options|any)\s*\(\s*['"`]/"""
    r"""|\b(?:app|router|bp|blueprint)\.(?:get|post|put|patch|delete|all|route)\s*\("""
    r"""|\b(?:HandleFunc|Handle|path|re_path|add_url_rule|add_api_route)\s*\(\s*r?['"`]"""
    r"""|^\s*(?:(?:export|default|pub|public|private|protected|internal|static|final|override|virtual|abstract|async|suspend)\s+)*(?:def|function|func|fn|fun|sub)\b"""
    r"""|^\s*(?:(?:public|private|protected|internal|static|final|override|virtual|abstract|async|synchronized)\s+)+[\w<>\[\],.?\s]*\("""
    r"""|^\s*(?:[\w<>\[\].?]+\s+)?[\w$]+\s*\([^;=]*\)\s*(?::\s*[\w<>\[\]. |]+|throws\s[\w,. ]+)?\{\s*$""", re.I)
SCAN_NOUN = re.compile(  # "no vulnerability scan ran": the scan is missing. Any other wording ("found anything", "failed", "reports") stays a claim
    r"(?:\s+|-)(?:scan|scanner|scanning|check|database|data|feed|tool|assessment|tracker|template)s?\b(?:\s+(?:step|job|stage)\b)?(?=\s*(?:$|[.;)]|because\b"
    r"|(?:[,:(]|(?:and|or|here|in|on|for|of)\b)(?!.*\b(?:found|failed|flagged|reported|detected|anything)\b)"
    r"|(?:(?:was|were|is|are|has|have|could|can|be|been)\s+)*(?:ran|run|completed|finished|possible|available|installed|configured|performed|attempted|done|used|read|loaded|set up|reachable|covers?|supports?)\b))", I)
TOP_DIRS = {"Users", "home", "private", "tmp", "var", "etc", "opt", "usr", "root", "mnt", "srv", "Volumes"}
SKIP_FILES = {"", "-", "n/a", "none", "—"}


def cells(line):
    """Split a table row on `|`, honoring backtick spans and `\\|`."""
    out, cur, tick, i = [], [], False, 0
    line = line.strip()
    while i < len(line):
        ch = line[i]
        if ch == "\\" and line[i + 1:i + 2] == "|":
            cur.append("|"); i += 2; continue
        if ch == "`":
            tick = not tick
        if ch == "|" and not tick:
            out.append("".join(cur).strip()); cur = []
        else:
            cur.append(ch)
        i += 1
    out.append("".join(cur).strip())
    if line.startswith("|"):
        out = out[1:]
    if line.endswith("|") and not line.endswith("\\|") and out:
        out = out[:-1]
    return out


def split(text, ends=False):
    """The one line split: lint() numbers lines and --fix replaces them by the same rule (`str.splitlines`)."""
    return text.splitlines(ends)


def resolve(tok, root):
    """Return (realpath, line1, line2, error) for a cited token."""
    m = CITE.fullmatch(tok)
    if not m:
        return None, 0, 0, f"unparseable citation {tok!r}"
    p = m.group(1)
    if os.path.isabs(p) or ".." in p.split("/"):
        return None, 0, 0, f"citation escapes --root: {p}"
    rr = os.path.realpath(root)
    full = os.path.realpath(os.path.join(rr, p))
    if os.path.commonpath([rr, full]) != rr:
        return None, 0, 0, f"citation escapes --root: {p}"
    if not os.path.isfile(full):
        return None, 0, 0, f"cited path does not exist: {p}"
    a = b = 0
    if m.group(2):
        with open(full, errors="replace") as f:
            n = sum(1 for _ in f)
        for k, spec in enumerate(m.group(2).split(",")):
            x, _, y = spec.partition("-")
            x, y = int(x), int(y or 0)
            if not 1 <= x <= n or (y and not x <= y <= n):
                return None, 0, 0, f"cited line {spec} out of range ({p} has {n} lines)"
            if k == 0:
                a, b = x, y
    return full, a, b, None


def sink_problem(cls, full, a, b, finding):
    """Rule text when the cited line (+-2) is off the class's sink, or the class mismatches the line; else None."""
    lines = open(full, errors="replace").read().splitlines()
    one = lines[a - 1]
    near = lines[max(a - 3, 0):(b or a) + 2]
    win = "\n".join(near)
    if cls == "pii-in-log":
        if LOG.search(win) and CRED.search(one) and not PII.search(one):
            return "class-mismatch", "logged value names a credential (key/token/secret/password): use secret-in-log"
        if OUT.search(one) and not LOG.search(win):
            return "class-mismatch", "line is an outbound call, not a log call: use pii-data"
    if cls in SINKS:
        rx, what = SINKS[cls]
        if not re.search(rx, win, I):
            calls = "\n".join(x for x in near if not NOT_A_CALL_LINE.search(x))
            named = (m.group(1) for t in CODE.findall(finding) if (m := NAME.fullmatch(t.strip())))
            if not any(re.search(rf"(?<![\w$]){re.escape(n)}\(", calls) for n in named):
                return "finding-not-on-sink", (f"[{cls}] cited line +-2 shows no {what} the check knows: cite the sink line, not the route/helper; "
                                               "if this line is the sink, name its call in backticks")


def csrf_check(live, add):
    """Cookie/session POST/PUT/PATCH/DELETE inventory rows need csrf=<defence>; csrf=none needs a `- [csrf]` finding."""
    rows, fnd, inv, invlv = [], [], False, 0
    nd = lambda x: re.sub(r"^(?:\./)+", "", x)
    for k, l in enumerate(live):
        if h := re.match(r"#+\s+(.*)", l):
            lv = len(l) - len(l.lstrip("#"))
            if not (inv and lv > invlv):  # a sub-heading stays inside the inventory
                inv, invlv = bool(re.search(SECTIONS["missing-route-inventory"], h.group(1), re.I)), lv
            continue
        lm = re.match(r"\s*(?:[-*]|\d+[.)])\s+(.*)", l)
        if not lm:
            continue
        t = lm.group(1).replace("`", "").replace("**", "")
        if m := re.match(r"\[csrf\]\s+(\S+?):(\d+)\b", t, re.I):
            fnd.append((nd(m.group(1)), int(m.group(2)), t))
        elif inv and (m := re.match(r"(\w+)\s+(\S+)\s", t)) and (c := re.findall(r"([^\s:]+\.\w+):(\d+)", t)):
            rows.append((k, m.group(1).upper(), m.group(2).rstrip(".,;:)]"), nd(c[0][0]), int(c[0][1]), t))
    for k, meth, route, f, ln, t in rows:
        a = re.search(r"\bauth=(\S+)", t)
        if meth not in ("POST", "PUT", "PATCH", "DELETE") or not a or not re.search(r"cookie|session", a.group(1), re.I):
            continue
        c = re.search(r"\bcsrf=(\S+)", t)
        if not c:
            add(k, "inventory-no-csrf", "cookie/session state-changing route needs `csrf=<none|token|origin|samesite|n/a>`: " + t[:60])
        elif c.group(1).strip(".,;:)]'\"").lower() in ("none", "no", "off", "false", "disabled", "missing", "absent"):
            end = min((x[4] for x in rows if x[3] == f and x[4] > ln), default=10**9)
            if not any((re.search(rf"(?<![\w/]){re.escape(route)}(?![\w/-])", x[2]) or x[0] == f and ln <= x[1] < end) for x in fnd):
                add(k, "csrf-unfiled", "file a [csrf] finding at the line that commits the change (name the route path), or name the defence in csrf=: " + t[:60])


def lint(path, root, text=None):
    raw = split(text if text is not None else sys.stdin.read() if path == "-" else open(path, errors="replace").read())
    live, fence = [], False  # fenced lines are blanked, indexes preserved
    for l in raw:
        if l.lstrip().startswith("```"):
            fence = not fence
            live.append("")
        else:
            live.append("" if fence else l)
    out = []
    add = lambda i, rule, msg: out.append(f"{os.path.basename(path)}:{i + 1}: {rule}: {msg}")
    heads = [(i, len(m.group(1)), m.group(2).strip()) for i, l in enumerate(live) if (m := re.match(r"(#+)\s+(.*)", l))]

    def body(n):  # lines of heading n, up to the next heading of equal or higher level
        i, lv, _ = heads[n]
        end = next((j for j, l2, _ in heads[n + 1:] if l2 <= lv), len(live))
        return i + 1, end

    for rule, rx in SECTIONS.items():
        if not any(re.search(rx, t, re.I) for _, _, t in heads):
            add(0, rule, "required section missing")
    for n, (i, _, t) in enumerate(heads):
        if re.search(SECTIONS["missing-route-inventory"], t, re.I):  # one route per line, exactly one resolving repo-relative path:line
            a, b = body(n)
            if not any(live[k].strip() for k in range(a, b)):
                add(a - 1, "missing-route-inventory", "empty inventory: list the routes or write `- none`")
            for k in range(a, b):
                if re.match(r"\s*[-*]\s+none\s*$", live[k], re.I):
                    continue
                if re.match(r"\s*(?:[-*]|\d+[.)])\s", live[k]):
                    cites = re.findall(r"[^\s:`]+\.\w+:\d+(?:-\d+)?", live[k])  # an extension keeps `host:8080` from counting
                    if len(cites) != 1 or resolve(cites[0], root)[3]:
                        add(k, "inventory-no-cite", f"route line needs exactly one repo-relative path:line that exists under --root: {live[k].strip()[:60]!r}")
                elif live[k].strip():
                    add(k, "inventory-not-list", f"inventory line is not a list item: {live[k].strip()[:60]!r}")
    csrf_check(live, add)
    not_run, stopped = {}, set()  # stopped: tools named inside a longer NOT RUN name
    for n, (i, _, t) in enumerate(heads):
        if re.search(r"not[ _-]?run", t, re.I):
            a, b = body(n)
            for k in range(a, b):
                if not re.match(r"\s*[-*]\s", live[k]):
                    continue
                # one word, or a whole name with blanks or slashes up to the first `: ` or ` — `
                m = (re.match(r"\s*[-*]\s*`?([\w.-]+)`?\s*(?:[:—-]\s*(\S.*))?$", live[k])
                     or re.match(r"\s*[-*]\s+(.+?)(?::\s+|\s+—\s+)(\S.*)$", live[k]))
                if not m or not m.group(2):
                    add(k, "not-run-no-reason", f"NOT RUN entry needs `tool: reason`: {live[k].strip()!r}")
                else:
                    name = re.sub(r"[`*]", "", m.group(1)).strip().lower()
                    not_run[name] = m.group(2)
                    if not re.search(r"\s[pr]/\w|\bpack\b", name):  # "npm audit" or "semgrep (CE)" is the tool; "semgrep p/default pack" is one part of it
                        stopped |= {re.sub(r"\s+", "-", name), *re.findall(r"[\w.-]+", name)}
    for n, (i, _, t) in enumerate(heads):
        if re.match(r"findings\s*(?:\(|$)", t, re.I):
            a, b = body(n)
            skip = False
            for k in range(a, b):
                if h := re.match(r"#+\s+(.*)", live[k]):  # attack-path / chain subsections cite every link
                    skip = bool(re.search(r"attack|chain", h.group(1), re.I))
                    continue
                lm = re.match(r"(?:[-*]|\d+[.)])\s+", live[k])  # top-level list items; prose and indented lines pass
                if skip or not lm:
                    continue
                l = live[k][lm.end():].replace("`", "").replace("**", "")
                m = FINDING.match(l)
                if not m or m.group(1).lower() not in CLASSES:
                    add(k, "finding-no-class", f"Findings line needs `[<class>] <path>:<line> <severity>: <text>` with a known class: {l.strip()[:60]!r}")
                elif err := resolve(m.group(2), root)[3] if re.search(r":\d", m.group(2)) else "finding needs path:line":
                    add(k, "bad-citation", err)
                elif "," in m.group(2) or any(not resolve(c, root)[3] for c in re.findall(r"[\w/.-]+\.\w+:\d+", l[m.end() - 1:].split("evidence:")[0])):
                    add(k, "finding-multi-cite", "one primary path:line per finding; put other cites after `evidence:`")
                elif ":" in m.group(2) and (sp := sink_problem(m.group(1).lower(), *resolve(m.group(2), root)[:3], live[k])):
                    add(k, *sp)
    rows, in_table = [], set()
    for n, (i, _, t) in enumerate(heads):
        if not re.search(SECTIONS["missing-table"], t, re.I):
            continue
        a, b = body(n)
        k = a
        while k < b:
            if not live[k].lstrip().startswith("|"):
                k += 1; continue
            s = k
            while k < b and live[k].lstrip().startswith("|"):
                k += 1
            blk = list(range(s, k))
            hdr = [h.lower() for h in cells(live[s])]
            if len(blk) < 2 or not SEP.fullmatch(live[s + 1].strip()) or "item" not in hdr or "status" not in hdr:
                add(s, "malformed-table", "table needs a header with Item and Status, then a `---` separator row")
                continue
            col = {h: j for j, h in enumerate(hdr)}
            for r in blk[2:]:
                c = cells(live[r])
                rows.append((r, {h: (c[j] if j < len(c) else "") for h, j in col.items()}))
    if not rows:
        add(0, "missing-table", "per-standard table has no rows")
    tools = {w for _, r in rows for w in re.findall(r"[\w.-]+", r.get("basis", "").lower())} | set(not_run)
    unchecked = 0
    for i, r in rows:
        in_table.add(i)
        st = re.sub(r"[\s_]+", "-", re.sub(r"[*`]", "", r.get("status", "")).strip().lower())
        item = r.get("item", "?")
        if st not in STATUSES:
            add(i, "unstatused-item", f"item {item!r} status {st!r} not pass/fail/not-checked")
            continue
        basis = r.get("basis", "").lower()
        toks = set(re.findall(r"[\w.-]+", re.sub(r"guided:[\w.-]+", " ", basis)))
        toks.discard("tool")
        guided = re.search(r"guided:[\w.-]+", basis)
        has_tool = "tool:" in basis
        files, cited = [], []
        for tok in re.split(FILES_SPLIT, r.get("files", "").replace("`", "")):
            if tok.lower() in SKIP_FILES:
                continue
            full, _, _, err = resolve(tok, root)
            if err:
                add(i, "bad-citation", err)
            else:
                cited.append(full)
        if st == "pass":
            off = toks & set(not_run) | set(re.findall(r"tool:\s*`?([\w.-]+)", basis)) & stopped
            if has_tool and off:
                add(i, "pass-tool-not-run", f"pass for {item!r} but tool {sorted(off)[0]} is in NOT RUN")
            elif not has_tool and not guided:
                add(i, "pass-no-check", f"pass for {item!r} has no `tool:<name>` or `guided:<id>` basis")
            if guided and not has_tool:
                if not cited:
                    add(i, "guided-pass-no-files", f"guided pass for {item!r} cites no existing file")
                neg = CODE.findall(r.get("negative", ""))
                if not neg:
                    add(i, "guided-pass-no-negative", f"guided pass for {item!r} has no quoted negative")
                else:
                    text = [" ".join(open(f, errors="replace").read().split()) for f in cited]
                    for q in neg:
                        if not any(" ".join(q.split()) in t for t in text):
                            add(i, "guided-pass-negative-not-in-files", f"quoted negative {q!r} not found in a cited file")
        elif st == "not-checked" and not (toks & {k for k, v in not_run.items() if v.strip()}):
            unchecked += 1
    if rows and unchecked / len(rows) > 0.4:
        add(0, "too-many-not-checked", f"{unchecked}/{len(rows)} items not checked without a NOT RUN reason (>40%)")
    # claim scan units: a table row (Item column exempt) or a paragraph (lines joined)
    units, para = [], []
    for i, l in enumerate(live + [""]):
        plain = l.strip() and not re.match(r"#+\s", l) and not l.lstrip().startswith("|") and not SEP.fullmatch(l.strip())
        if plain:
            para.append((i, l.strip()))
            continue
        if para:
            units.append((para[0][0], "\n".join(t for _, t in para), [t for _, t in para]))
            para = []
        if i in in_table:
            units.append((i, " | ".join(cells(l)[1:]), []))
    for i, txt, lines in units:
        for j, t in ((j, tok.strip()) for j, l in enumerate(lines) for tok in CODE.findall(l)):
            if t.startswith("/") and not re.search(r":\d|#L\d", t) and t.split("/")[1] not in TOP_DIRS and not os.path.exists(t):
                continue  # a web address such as `/my/profile.json`, not a file of this computer
            if PROSE_PATH.fullmatch(t) and re.search(r"[/:#]", t) and not re.search(r"\s", t) and not ROUTE.fullmatch(t) and (re.search(r"\.[a-z][a-z0-9]{0,7}(?=[:#]|$)|:\d|#L\d", t) or t.split("/")[0] not in ("", "..") and os.path.exists(os.path.join(root, t.split("/")[0]))):  # prose like `net/http` has no extension or line, and no such top dir
                if err := resolve(t, root)[3]:
                    add(i + j, "bad-citation", err)
        bare = CODE.sub(" ", txt)
        for m in re.finditer(r"(?<![\w/.:-])[\w-]+\.(?!(?:com|net|org|io|dev|local)\b)[a-z]{1,8}:\d+", bare):  # unquoted bare basename:line (host:port TLDs excepted)
            if err := resolve(m.group(0), root)[3]:
                add(i + bare.count("\n", 0, m.start()), "bad-citation", err)
        prose = re.sub(r"(?<!\w)[*_~]+|[*_~]+(?!\w)", "", CODE.sub(r"\1", txt))
        flat, pos = " ".join(prose.split()), 0
        word_line = [j for j, part in enumerate(prose.split("\n")) for _ in part.split()]  # which line each word of `flat` is on
        for sent in re.split(r"(?<=[.;!?])\s+|\s+\|\s+", flat):
            at = flat.find(sent, pos)
            pos = at + len(sent)
            for k, rx in enumerate(CLAIMS):
                for m in re.finditer(rx, sent, re.I):
                    if NEGATOR.search(sent[:m.start(m.lastindex or 0)].lower()):  # negator must reach the claim word
                        continue
                    if k in SCOPABLE:  # a tool result scoped by tool-name prefix or "in <path>"
                        pre = re.match(r"\s*[-*]?\s*`?([\w.-]+)`?\s*[:(]", sent)
                        if (pre and pre.group(1).lower() in tools) or re.search(r"\bin\s+[\w./-]+(\.\w{1,8}\b|/)", sent[m.end():]):
                            continue
                    cookie = re.search(r"\bcookies?\b|httponly|samesite", sent, re.I)
                    if re.search(r"\bSecure\b", m.group(0)) and cookie or re.match(r"\s+(flag|attribute)\b", sent[m.end():], re.I):
                        continue  # cookie attribute, not a claim
                    if k == 0 and SCAN_NOUN.match(sent, m.end()):
                        continue  # says a scan or its data is missing, not that nothing is wrong
                    add(i + (word_line[flat.count(" ", 0, at + m.start())] if word_line else 0), "safety-claim", f"safety claim {m.group(0)!r}")
    return out


def apply_fixes(text, fixes):
    """Draft text with the `<line number>: <new text>` corrections applied together; exit 2 (nothing written) on bad input."""
    lines, new = split(text, True), {}
    given = fixes.split("\n")
    if given[-1] == "":
        given.pop()
    for g in given or [""]:
        m = re.fullmatch(r"(\d+):(.*?)\r?", g, re.S)
        if not m or not 1 <= int(m.group(1)) <= len(lines) + 1:
            print(f"bad correction {g[:100]!r}: need `<line number>: <new text>`, number 1 to {len(lines) + 1}; nothing changed", file=sys.stderr)
            sys.exit(2)
        rest = m.group(2)
        new.setdefault(int(m.group(1)), []).extend([rest[1:] if rest.startswith(" ") else rest] if rest else [])
    out = []
    for n, old in enumerate(lines + [""], 1):
        if n not in new:
            out.append(old)
            continue
        if old:
            was = split(old)[0]
            print(f"{n} was: {was[:100]}", file=sys.stderr)
        for x in new[n]:
            print(f"{n} {'new' if old else 'added'}: {x[:100]}", file=sys.stderr)
        if not new[n]:
            print(f"{n} removed", file=sys.stderr)
        elif old:
            out.append("\n".join(new[n]) + old[len(was):])
        else:
            if out and split(out[-1])[-1] == split(out[-1], True)[-1]:  # last line has no line end yet
                out.append("\n")
            out.append("".join(x + "\n" for x in new[n]))
    return "".join(out)


def show_flagged(violations, lines):
    """Print on stderr the present text of each flagged line, and where to add missing sections."""
    hits = [(int(m.group(1)), m.group(2)) for v in violations if (m := re.match(r"[^:]*:(\d+): (.*)", v, re.S))]
    whole = r"[\w-]+: (?:required section missing|per-standard table has no rows)$|too-many-not-checked: "  # about the report, not line 1
    for n in sorted({n for n, msg in hits if not re.match(whole, msg)}):
        if n <= len(lines):
            print(f"{n} now: {lines[n - 1][:160]}", file=sys.stderr)
    if any("required section missing" in msg for _, msg in hits):
        print(f"add missing sections as line {len(lines) + 1}", file=sys.stderr)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("report", nargs="?")
    ap.add_argument("--root", required=True)
    ap.add_argument("--part", type=int, metavar="N", help="chunk number: 1 truncates the draft kept for --root, others append stdin; print its line count")
    ap.add_argument("--done", action="store_true", help="lint the accumulated draft; delete it when it passes")
    ap.add_argument("--fix", action="store_true", help="replace lines of the kept draft from `<line number>: <new text>` on stdin, then lint it")
    a = ap.parse_args()
    drafted = a.done or a.fix
    if a.part is not None or drafted:  # chunked draft: Claude Code's bash parser denies commands of ~10,000+ chars
        if not os.path.isdir(a.root):
            print("usage: report_contract_lint.py (--part | --done | --fix) --root REPO", file=sys.stderr)
            sys.exit(2)
        draft = os.path.join(tempfile.gettempdir(), "rcl-" + hashlib.sha256(os.path.realpath(a.root).encode()).hexdigest()[:16] + ".md")
        side = draft + ".part"

        def safe(path, flags):  # O_NOFOLLOW; refuse unless owned by us and private (checked on the fd)
            try:
                fd = os.open(path, flags | os.O_NOFOLLOW, 0o600)
            except OSError as e:
                if e.errno == errno.ENOENT and not flags & os.O_CREAT:
                    return None
                print(f"cannot open draft: {e}", file=sys.stderr)
                sys.exit(2)
            st = os.fstat(fd)
            if st.st_uid != os.getuid() or st.st_mode & 0o077:
                os.close(fd)
                print(f"refusing draft {path}: not owned by you or not private", file=sys.stderr)
                sys.exit(2)
            return fd

        if a.part is not None:
            fd = safe(draft, os.O_RDWR | os.O_CREAT)
            sfd = safe(side, os.O_RDWR | os.O_CREAT)
            last = int(os.read(sfd, 20) or 0)
            if a.part != 1 and a.part != last + 1:
                print(f"part {a.part} out of order (last stored: {last}): resend from --part 1", file=sys.stderr)
                sys.exit(2)
            if a.part == 1:
                os.ftruncate(fd, 0)
            os.lseek(fd, 0, os.SEEK_END)
            os.write(fd, sys.stdin.read().encode())
            os.ftruncate(sfd, 0)
            os.pwrite(sfd, str(a.part).encode(), 0)
            os.lseek(fd, 0, os.SEEK_SET)
            print(sum(1 for _ in os.fdopen(fd, "rb")))
            sys.exit(0)
        fd = safe(draft, os.O_RDONLY)
        if fd is None:
            print("no draft: send --part chunks first", file=sys.stderr)
            sys.exit(2)
        with os.fdopen(fd, encoding="utf-8", errors="replace", newline="") as f:
            text = f.read()
        if a.fix:
            text = apply_fixes(text, sys.stdin.read())
            tfd, tmp = tempfile.mkstemp(dir=os.path.dirname(draft), prefix="rcl-")  # private; renamed over the draft, so never half a file
            try:
                with os.fdopen(tfd, "w", encoding="utf-8", newline="") as f:
                    f.write(text)
                os.replace(tmp, draft)
            finally:
                if os.path.lexists(tmp):
                    os.remove(tmp)
        a.report = draft
    elif not a.report:
        ap.error("REPORT required")
    if (a.report != "-" and not os.path.isfile(a.report)) or not os.path.isdir(a.root):
        print("usage: report_contract_lint.py REPORT.md --root REPO", file=sys.stderr)
        sys.exit(2)
    v = lint(a.report, a.root, text if drafted else None)
    if drafted and not v:
        for f in (draft, side):
            if os.path.lexists(f):
                os.remove(f)
    print("\n".join(v) if v else "ok: emit this exact draft as your final answer, verbatim" if drafted else "ok")
    if v and drafted:
        show_flagged(v, split(text))
    if v:  # stderr keeps the stdout contract (one violation per line); this is the stop sign at the decision point
        print("FAIL: this report is not deliverable. " + ("The draft is kept: send only the flagged lines, as `<line number>: <new text>`, to --fix --root REPO, change nothing else; then the corrected draft is your final answer. (--part 1 starts a new draft.) Deliver only a draft that printed ok." if drafted else "Fix only the flagged lines, change nothing else, and re-run the lint until it prints ok. Deliver only the text that passed."), file=sys.stderr)
    sys.exit(1 if v else 0)


if __name__ == "__main__":
    main()
