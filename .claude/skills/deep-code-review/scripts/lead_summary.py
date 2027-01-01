#!/usr/bin/env python3
"""The short answer of review_checks.sh --short: lead_summary.py ROWS.json FOLDER FILES RAN MISSING NOTRUN.

With --person before ROWS.json: what review_checks.sh prints at a terminal (see terminal()). Without it: prints at most 9,000 characters: a first line (folder, number of files, the file with all rows, the number of rows), one line per tool and rule (count,
first message, up to three file:line, up to five for possible secrets, source files first) worst severity first and else in the order the rows already have (a rule with several severities says which place is critical or high), the checks that ran, one `- tool: reason` line per check that did not run
(the form report_contract_lint.py reads under NOT RUN), the same for each check that covered only a part, and a reminder. When the limit
presses, the first rules stay whole and the last ones share one line with their counts; only if the names do not all fit does that line end with a
count of the rest. RAN, MISSING and NOTRUN are the shell's own lists. Reads ROWS.json, writes stdout only; row text comes
from the scanned project, so control characters are replaced. Exit 2 when the rows cannot be read.
"""
import json
import re
import sys

LIMIT, NOT_RUN_LIMIT = 9000, 3500
SECRET_PLACES = 5  # places of a possible-secret rule; with seven or more, short answers of measured scans lost over three whole rules
NO_FILE = ("", ".", "-")
LAST = "0 rows is not a clean result. Nothing else was looked for."


SECRET_TOOLS = ("gitleaks", "gitleaks-history", "trufflehog", "detect-secrets", "secret-exposure")  # and trivy's lower-case rule ids, as in review_checks.sh
EXAMPLE_PLACE = re.compile(r"\.(?:example|sample|template|mdx?|rst)$|(?:^|/)template\.env$|(?:^|/)(?:examples|docs)/", re.I)
LAST_PLACE = re.compile(
    r"(?:^|/)(?:tests?|__tests__|specs?|e2e|cypress|testdata|fixtures?|__fixtures__|mocks?|__mocks__|snapshots?|__snapshots__)/"
    r"|(?:^|/)(?:locales?|i18n|lang)/(?:.*\.(?:ya?ml|json|po|properties|toml|xlf)$|[a-z]{2}(?:[-_][a-z]{2,4})?[/.])"  # data, or named for a language; other files there are code
    r"|(?:^|/)(?:test_[^/]*|[^/]*_(?:test|spec)\.[a-z]+|[^/]*\.(?:test|spec)\.[a-z]+|conftest\.py)$|\.snap$"
    r"|\.lockb?$|(?:^|/)(?:package-lock\.json|npm-shrinkwrap\.json|pnpm-lock\.yaml|go\.sum)$"
    r"|(?:^|/)\.[^/]*(?:ignore|-allow)$|\.baseline$|(?:^|/)[^/]*(?:secrets|gitleaks|semgrep|bandit|trivy)[^/]*baseline[^/]*$", re.I)


def group(file):
    """Where a place stands in its rule: 0 source and configuration, 1 templates, examples and Markdown files, 2 tests, translations and scanner lists."""
    return 2 if LAST_PLACE.search(file) else 1 if EXAMPLE_PLACE.search(file) else 0


RANK = {"critical": 3, "high": 2, "error": 2, "medium": 1, "warning": 1}  # 0: low, unrated and rows that say nothing
SAID = re.compile(r"^(critical|high|error|medium|warning): |\[CWE-\d+, (critical|high|error|medium|warning)\]", re.I)  # a scanner's own word in the message


# secret_exposure_triage.py says how urgent a leaked secret is in the rule name: p0 assume compromised, p1 rotate first,
# p2 rotate next (history), p3 rotate last (a tag or side branch), p4 not assessable.
EXPOSURE = {"exposure-p0": 3, "exposure-p1": 2, "exposure-p2": 1, "exposure-p3": 0, "exposure-p4": 0}


def rank(row):
    """How high a row is listed, 0 to 4. 4: a known exploited vulnerability (`kev`), whatever its severity. Else by its `severity`, else by the word the scanner put in the message."""
    if row.get("kev") or row.get("rule") == "kev":
        return 4
    if row.get("tool") == "secret-exposure":
        return EXPOSURE.get(row.get("rule"), 0)
    m = None if row.get("severity") else SAID.search(row["message"])
    return RANK.get(str(row.get("severity") or (m and (m[1] or m[2])) or "").lower(), 0)


def clean(text, limit):
    """One printable line of at most limit characters, cut at a word where one is near."""
    text = "".join(c if c.isprintable() else " " for c in str(text))
    if len(text) <= limit:
        return text
    cut = text[: max(limit - 3, 0) + 1]
    space = cut.rfind(" ")
    return (cut[:space] if space > limit // 2 else cut[:-1]).rstrip() + "..."


def checks(ran, missing):
    """The names of the checks that ran, once each and without the part labels, from the shell's lists."""
    absent = {t.split("(")[0] for t in missing.split()}
    return [t for t in dict.fromkeys(t.split("(")[0] for t in ran.split()) if t not in absent]


def not_run(rows, ran, missing, notrun):
    """The `- tool: reason` lines, one per tool with one reason (a tool that did not run at all says why that was, else one about the whole check comes before one about a file) and the number of its other not-checked rows, at most NOT_RUN_LIMIT characters; no tool is left out."""
    seen, texts = {}, {}

    def note(tool, why):
        tool = re.sub(r"[^\w.-]", "_", tool)[:40]
        seen.setdefault(tool, why)
        return tool

    for r in sorted((r for r in rows if r["rule"] == "not-checked"), key=lambda r: r["file"] not in NO_FILE):
        why = r["message"] if r["file"] in NO_FILE else f"{r['file']}: {r['message']}"
        texts.setdefault(note(r["tool"], why), []).append(why)
    for tool in missing.split():
        note(tool, "not installed")
    names = checks(ran, missing)
    for tool, why in re.findall(r"(?:^|, )([^,()]+?) \(((?:[^()]|\([^()]*\))*)\)", notrun):
        if tool.startswith("all "):  # a cut run: its review_checks row says it already
            continue
        if " " not in tool and tool in seen and tool not in names:
            seen[tool] = why  # the whole check failed after a part of it was left out
        note(tool.split()[0], why)
    for tool, part in re.findall(r"([^\s(]+)\(([^)]*)\)", ran):
        note(tool, f"covered only a part ({part})")
    more = {tool: sum(x != why for x in texts.get(tool, ())) for tool, why in seen.items()}
    width = 200
    while True:
        lines = [f"- {tool}: {clean(why, width).strip() or 'no reason given'}" + (f" (+{more[tool]} more in leads.json)" if more[tool] else "") for tool, why in seen.items()]
        if sum(len(x) + 1 for x in lines) <= NOT_RUN_LIMIT or width <= 12:
            return lines
        width -= 4


def summary(rows, folder, files, ran, missing, notrun, path):
    """The answer as a list of lines, together at most LIMIT characters."""
    head = f"Leads for {clean(folder, 600)}; scanned: {files}; all rows: {path} ({len(rows)} rows; messages of the run: leads.log beside it)"
    names = checks(ran, missing)
    lines = not_run(rows, ran, missing, notrun)
    held = {t.split("(")[0] for t in ran.split() if t.endswith("(errors)")} - {"semgrep", "trufflehog"}  # half read: under "Did not run", so a pass on it is refused
    part = [x for x in lines if x[2:].split(":")[0] in names and x[2:].split(":")[0] not in held]  # apart: under NOT RUN such a line makes report_contract_lint.py refuse every pass this check backs
    tail = ["Checks that ran: " + clean(" ".join(names) or "none", 900)]
    for title, some in (("Did not run, or was left out:", [x for x in lines if x not in part]), ("Ran, but covered only a part:", part)):
        tail += [title, *some] if some else []
    tail.append(LAST)
    groups = {}
    for r in rows:  # first appearance keeps the order review_checks.sh sorted them in
        if r["rule"] != "not-checked":
            groups.setdefault((r["tool"], r["rule"]), []).append(r)
    blocks, names, bad, counts = [], [], [], []
    for (tool, rule), g in sorted(groups.items(), key=lambda kv: -max((n for n in map(rank, kv[1]) if n > 1), default=0)):  # high and above first, worst first; the sort keeps the rows' order for the rest
        worst = max(g, key=rank)
        name, message, mixed = clean(f"{tool}/{rule}", 90), worst["message"], len({rank(r) for r in g}) > 1
        places = {}  # place -> (rank, group), worst first, then group 0; the sort keeps the rows' order within both
        for r in sorted((r for r in g if r["file"] not in NO_FILE), key=lambda r: (-rank(r), group(r["file"]))):
            places.setdefault(clean(f"{r['file']}:{r['line']}" if r["line"] else r["file"], 160), (rank(r), group(r["file"])))
        secret = tool in SECRET_TOOLS or (tool == "trivy" and rule.islower())
        most = max(3, min(SECRET_PLACES, sum(x < 2 for _, x in places.values()))) if secret else 3
        shown = [f"   {p}" + ({4: " known exploited", 3: " critical", 2: " high"}.get(n, "") if mixed else "") for p, (n, _) in list(places.items())[:most]]
        bad.append(rank(worst) > 1)
        if len(places) > most:
            rated = [f"{n} {w}" for w in ("high", "medium", "low") if (n := sum(r.get("severity") == w for r in g))] if secret and mixed else []  # counts of all rows of the rule
            shown[-1] += f" (+{len(places) - most} more in leads.json{': ' + ', '.join(rated) + ' in all' if rated else ''})"
        agreed = sum(r.get("tier") == "corroborated" for r in g)
        blocks.append([f"{len(g)} x {name}{f' ({agreed} corroborated)' if agreed else ''}: {clean(message, 160)}", *shown])
        names.append(f"{name} ({len(g)})")
        counts.append(len(g))
    room = LIMIT - sum(len(x) + 1 for x in [head, *tail]) - 100  # 100: the words around the shared line
    rest = sum(len(x) + 2 for x in names)
    whole, used, all_named = 0, 0, rest <= room
    while whole < len(blocks):  # whole rules from the top, while the names of all the others still fit, else up to half of the room
        used += sum(len(x) + 1 for x in blocks[whole])
        rest -= len(names[whole]) + 2
        owed = sum(len(n) + 2 for n, b in zip(names[whole + 1:], bad[whole + 1:]) if b)  # every high, critical or known exploited rule is still to be named
        if used + rest * all_named > room / (2 - all_named) or used + min(owed, room // 2) > room:
            used -= sum(len(x) + 1 for x in blocks[whole])
            break
        whole += 1
    out = [head] + [x for b in blocks[:whole] for x in b]
    if whole < len(blocks):
        last = whole
        while last < len(names) and used + len(names[last]) + 2 <= room:
            used += len(names[last]) + 2
            last += 1
        left = sum(counts[last:])
        out.append("more rules (rows in the file): " + "; ".join(names[whole:last]) + (f"; and {len(names) - last} more rules ({left} rows): see the file" if left else ""))
    if not blocks:
        out.append("No finding in what ran.")
    return out + tail


def terminal(rows, folder, files, ran, missing, notrun, path):
    """What a person at a terminal sees: counts per severity, the meaning of exit code 0, the checks that did not run, the worst ten places (file and line) one line each, then the file with all rows. Writes nothing."""
    found = sorted((r for r in rows if r["rule"] != "not-checked"), key=lambda r: (-rank(r), r.get("tool") != "secret-exposure", r.get("new") is not True, group(r["file"])))
    words = ("low or unrated", "medium", "high", "critical", "known exploited")
    have = [rank(r) for r in found]
    counts = ", ".join(f"{have.count(n)} {words[n]}" for n in (4, 3, 2, 1, 0) if have.count(n))
    out = [f"Review checks of {clean(folder, 600)} ({files}): {len(found)} findings{': ' + counts if counts else ''}.",
           "Exit code 0 means the checks ran; it says nothing about the findings."]
    some = not_run(rows, ran, missing, notrun)
    out += ["Did not run, or covered only a part:", *some] if some else ["Every check with work here ran."]
    places = {}  # file and line -> its rows, the first one is shown; a row without a line stands alone
    for i, r in enumerate(found):
        places.setdefault((r["file"], r["line"]) if r["line"] and r["file"] not in NO_FILE else i, []).append(r)
    top = f"{min(10, len(places))} of {len(found)} findings" if len(places) == len(found) else f"{min(10, len(places))} of {len(places)} places ({len(found)} findings, one line per place)"
    out.append(f"Worst {top} (leads: verify each against the code):" if found else "No finding in what ran. 0 rows is not a clean result.")
    for g in list(places.values())[:10]:
        r = g[0]
        place = "(no file)" if r["file"] in NO_FILE else f"{r['file']}:{r['line']}" if r["line"] else r["file"]
        # secret-exposure is derived from the gitleaks report and the history scan is gitleaks too: neither is a second tool
        tools = len({x["tool"].removesuffix("-history") for x in g if x["tool"] != "secret-exposure"})
        more = f"  ({len(g)} findings here, from {tools} tool{'s' if tools != 1 else ''})" if len(g) > 1 else ""
        out.append(f"  {words[rank(r)]}  {clean(place, 160)}  {clean(r['tool'] + '/' + r['rule'], 90)}: {clean(r['message'], 120)}{more}")
    out.append(f"All {len(rows)} rows (JSON): {path}  (messages of the run: leads.log beside it; pipe or redirect the command to get the JSON on stdout)")
    return out


def main(argv):
    """Print the summary of ROWS.json (with --person first: the one for a terminal); 2 on a usage or read error."""
    make = terminal if argv[:1] == ["--person"] else summary
    argv = argv[make is terminal:]
    if len(argv) != 6:
        print(__doc__.splitlines()[0])
        return 2
    path, folder, files, ran, missing, notrun = argv
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    try:
        with open(path, encoding="utf-8") as fh:
            print("\n".join(make(json.load(fh), folder, files, ran, missing, notrun, path)))
    except (OSError, ValueError, KeyError, TypeError) as e:
        print(f"review_checks: cannot make the summary, read the rows in {path}: {type(e).__name__}: {clean(e, 200)}")
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
