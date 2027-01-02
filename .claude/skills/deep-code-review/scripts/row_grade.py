#!/usr/bin/env python3
"""Per-rule corrections to scanner rows, applied by review_checks.sh after its same-defect merges. No row is added or dropped."""
import re


def _weak_hash(r, names):
    """CWE-328 (weak hash) for a B324/S324 row that carries 327 (broken or risky algorithm, its parent) or, ruff's, no CWE."""
    if not names & {("bandit", "B324"), ("ruff-security", "S324")}:
        return
    if r["rule"] not in ("B324", "S324") and not re.search(r"hash|md5|sha-?1", r["rule"], re.I):
        return  # another claim on the same line (a weak cipher) keeps its own class
    for k in ("message", "text"):
        new = r[k].replace("[CWE-327", "[CWE-328", 1)
        r[k] = new if new != r[k] or "[CWE-" in r[k] else r[k] + " [CWE-328]"


def _inserts(r):
    """True when one of the ten lines from the row's line on holds `values(`: ruff's S608 misses `VALUES(` written without a space."""
    try:
        with open(r["file"], encoding="utf-8", errors="replace") as f:
            line = "".join(x for i, x in enumerate(f, 1) if 0 <= i - r["line"] < 10)
    except OSError:
        return True  # not readable: keep the finding
    return bool(re.search(r"\bvalues\s*\(", line, re.I))


def grade(rows, ran):
    """Relabel weak-hash rows and turn two noisy kinds of row into leads (message starts "lead: "), in place.

    rows: the check tool's row dicts (tool, rule, message, text, also). ran: names of the analyzers that ran.
    A row another tool's row was merged into ("also") is never made a lead on the Flask rule's account. Bandit's B608
    stays a finding when ruff-security did not run (its silence then says nothing) and when `values(` follows within ten lines.
    Paths are read from the working directory. Run once per row set.
    """
    for r in rows:
        # "also" holds dicts after a cross-tool merge and "tool RULE: message" strings after the bandit and ruff twin collapse.
        names = {(r["tool"], r["rule"])} | {(a["tool"], a["rule"]) if isinstance(a, dict) else tuple(a.split(":", 1)[0].split(" ", 1)) for a in r.get("also", [])}
        _weak_hash(r, names)
        # An audit rule: it fires on any non-literal make_response() argument and traces neither input nor content type.
        flask = r["tool"] == "semgrep" and r["rule"].endswith(".make-response-with-unknown-content") and not r.get("also")
        # B608 matches the shape of a string: an f-string with nothing inserted counts too. S608 asks for an insertion.
        sql = r["tool"] == "bandit" and r["rule"] == "B608" and "ruff-security" in ran and ("ruff-security", "S608") not in names and not _inserts(r)
        if flask or sql:
            r["message"] = "lead: " + r["message"]
            r["text"] = r["text"].replace(": ", ": lead: ", 1)
    return rows
