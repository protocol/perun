#!/usr/bin/env python3
"""findings_register_check.py - check a findings-register TSV for wrong due dates and rediscovered findings.

Usage: findings_register_check.py REGISTER.tsv [--window critical=7,high=30,medium=60,low=90]
Input: a TSV with a header row naming at least the columns id, severity, first_detected, due, fingerprint (any order,
extra columns ignored; dates are YYYY-MM-DD). Output, one line per flag on stdout:
  due-mismatch   a row whose due date is not first_detected plus its severity window (the expected date is printed)
  no-window      a row whose severity has no window (nothing to derive a due date from)
  duplicate      two or more rows share a fingerprint: fold them into the row with the earliest first_detected, which
                 keeps its first detection date and its recorded severity; the later rows are the same finding
The default windows (critical 7, high 30, medium 60, low 90 days) are only an example of a severity-based policy, not a
standard; pass --window to use your own. Severity names match case-insensitively. A blank fingerprint is never a
duplicate. Exit 0 clean (a clean run prints nothing; a header-only file is clean), 1 on any flag (an unknown severity is a flag),
2 on bad input with empty stdout (unreadable or non-UTF-8 file, missing column, short row, bad date, bad --window:
values must be integers from 0 to 3650, keys unique).
Side effects: none (read-only).
"""
import argparse, csv, datetime, sys

COLS = ("id", "severity", "first_detected", "due", "fingerprint")
EXAMPLE = {"critical": 7, "high": 30, "medium": 60, "low": 90}


def bad(msg):
    print("findings_register_check: " + msg, file=sys.stderr)
    sys.exit(2)


def day(s, where):
    try:
        return datetime.date.fromisoformat(s.strip())
    except ValueError:
        bad("%s: not a YYYY-MM-DD date: %r" % (where, s))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("register")
    ap.add_argument("--window", help="severity=days list, e.g. critical=7,high=30 (default: the example windows)")
    a = ap.parse_args()
    win = dict(EXAMPLE)
    if a.window is not None:
        win = {}
        for p in a.window.split(","):
            k, _, v = p.partition("=")
            try:
                d = int(v)
                ok = k.strip() and v.strip().isascii() and "_" not in v and 0 <= d <= 3650
            except ValueError:
                ok = False
            if not ok or k.strip().lower() in win:
                bad("bad or duplicate --window entry %r (want severity=days, 0-3650, unique)" % p)
            win[k.strip().lower()] = d
    try:
        with open(a.register, newline="", encoding="utf-8-sig") as f:
            rd = csv.DictReader(f, delimiter="\t")
            miss = [c for c in COLS if c not in (rd.fieldnames or [])]
            if miss:
                bad("missing column(s): " + ", ".join(miss))
            rows = list(rd)
    except (OSError, UnicodeDecodeError, csv.Error, ValueError) as e:
        bad("cannot read %s: %s" % (a.register, e))
    flags, seen = [], {}
    try:
        scan(rows, win, flags, seen)
    except OverflowError as e:
        bad("date out of range: %s" % e)
    if flags:
        print("\n".join(flags))
    sys.exit(1 if flags else 0)


def scan(rows, win, flags, seen):
    for n, r in enumerate(rows, 2):
        if any(r[c] is None for c in COLS):
            bad("line %d: too few fields" % n)
        first, due = day(r["first_detected"], "line %d first_detected" % n), day(r["due"], "line %d due" % n)
        sev = r["severity"].strip().lower()
        if sev not in win:
            flags.append("no-window\t%s\tseverity %r has no window" % (r["id"], r["severity"]))
        elif due != first + datetime.timedelta(days=win[sev]):
            flags.append("due-mismatch\t%s\tdue %s, expected %s (%s + %d days)" % (
                r["id"], due, first + datetime.timedelta(days=win[sev]), first, win[sev]))
        if r["fingerprint"].strip():
            seen.setdefault(r["fingerprint"].strip(), []).append((first, n, r))
    for fp, g in seen.items():
        if len(g) > 1:
            g.sort(key=lambda t: t[:2])
            keep = g[0][2]
            flags.append("duplicate\t%s\tfingerprint %s also in %s: fold into %s (first detected %s, severity %s)" % (
                keep["id"], fp, ", ".join(t[2]["id"] for t in g[1:]), keep["id"], g[0][0], keep["severity"]))


if __name__ == "__main__":
    main()
