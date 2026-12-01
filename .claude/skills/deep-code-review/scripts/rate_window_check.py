#!/usr/bin/env python3
"""Refuse a scored rate whose read does not start at the review window's start.

Usage: rate_window_check.py REVIEW.md   (formats: references/data-metrics.md, rate-window bullet)

Input lines (anywhere in the file):
  Window-start: <ISO-8601 datetime>
  Rate-score: <criterion> = <score> | read-start: <ISO-8601 datetime or YYYY-MM-DD> [| extra-hours: <n>]

A datetime read must equal the window start exactly (a datetime with no offset is read as UTC). A date-only
read passes only when its date equals the window start's date AND the line states extra-hours.
Exit 0 clean (also when the file holds no Rate-score line); 1 naming each bad score by line number;
2 on a missing/unparseable Window-start, an unparseable read-start, an unreadable file, or bad usage.
Read-only, stdlib only.
"""
import re
import sys
from datetime import datetime, timezone


def parse(s):
    d = datetime.fromisoformat(s.strip().replace("Z", "+00:00"))
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 1:
        print("usage: rate_window_check.py REVIEW.md")
        return 2
    try:
        lines = open(argv[0], encoding="utf-8").read().splitlines()
    except OSError as e:
        print(f"cannot read input: {e!r}")
        return 2
    start = None
    for ln in lines:
        m = re.match(r"\s*Window-start:\s*(\S+)\s*$", ln)
        if m:
            try:
                start = parse(m.group(1))
            except ValueError:
                print(f"bad Window-start: {m.group(1)}")
                return 2
            break
    if start is None:
        print("missing Window-start header")
        return 2
    bad = []
    for n, ln in enumerate(lines, 1):
        m = re.match(r"\s*Rate-score:\s*(.*?)\s*\|\s*read-start:\s*(\S+)(.*)$", ln)
        if not m:
            if ln.lstrip().startswith("Rate-score:"):
                bad.append(f"line {n}: no read-start: {ln.strip()}")
            continue
        name, rs, rest = m.groups()
        try:
            if re.fullmatch(r"\d{4}-\d{2}-\d{2}", rs):
                if rs != start.date().isoformat():
                    bad.append(f"line {n}: {name}: read date {rs} is not window start date {start.date()}")
                elif not re.search(r"extra-hours:\s*\d", rest):
                    bad.append(f"line {n}: {name}: date-only read must state extra-hours")
            elif parse(rs) != start:
                bad.append(f"line {n}: {name}: read starts {rs}, window starts {start.isoformat()}")
        except ValueError:
            print(f"line {n}: bad read-start: {rs}")
            return 2
    for b in bad:
        print(b)
    print("FAIL" if bad else "PASS")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
