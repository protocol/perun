#!/usr/bin/env python3
"""Records the day each blocking guard last fired, so a stale guard can be found and retired (#1592).

`fired(name)` keeps one `YYYY-MM-DD <guard>` line per guard in `~/.cache/perun/rail-fire.log`, plus one
`YYYY-MM-DD since` line saying when recording started. Nothing else is ever written: no command, path or text.
The file is bounded by construction (one line per guard). `PERUN_RAIL_LOG=off` turns it off; any other value
is used as the path. It never raises and never prints, so it cannot change a guard's verdict.

    python3 rail_log.py [--days N]   # guards with no fire in N days (default 60)
"""
import os
import re
import sys
import time  # not datetime: this runs inside a guard, and `time` costs nothing to import

NAMES = ("bypass_guard", "ceo_altitude_guard", "decision_gate", "destructive_guard", "finding_guard", "freeze_hook",
         "handback_cap", "heavy_gate", "lane_cwd_guard", "outcome_claim_guard", "privacy_guard", "run_budget",
         "stall_guard", "stamp_guard", "subagent_brief_lint")
LINE = re.compile(r"(\d{4}-\d{2}-\d{2}) ([a-z_]{1,40})")


def log_path() -> str:
    """The log file, or "" when recording is switched off."""
    p = os.environ.get("PERUN_RAIL_LOG", "")
    return "" if p.lower() in ("off", "0", "false") else os.path.expanduser(p or "~/.cache/perun/rail-fire.log")


def read(path: str) -> dict:
    """`{name: day}` from the log; a missing file is empty and any other line is ignored. Reads at most 64 KB."""
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            return {m[2]: m[1] for m in map(LINE.fullmatch, fh.read(65536).splitlines()) if m}
    except FileNotFoundError:
        return {}


def fired(name: str) -> None:
    """Note that `name` fired today. Writes at most once a day per guard; every failure is swallowed."""
    try:
        path, today = log_path(), time.strftime("%Y-%m-%d")
        if not path:
            return
        seen = read(path)
        if seen.get(name) == today:
            return
        seen.setdefault("since", today)
        seen[name] = today
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        tmp = f"{path}.{os.getpid()}"
        # ponytail: no lock; two guards firing in the same instant can drop one line, which its next fire restores
        with open(tmp, "w", encoding="utf-8") as fh:
            fh.write("".join(f"{d} {n}\n" for n, d in sorted(seen.items())))
        os.replace(tmp, path)
    except Exception:
        pass


def main(argv: list) -> int:
    """List the guards with no fire in `--days N` (default 60); says so when the log is too young to tell."""
    days = int(argv[argv.index("--days") + 1]) if "--days" in argv else 60
    path = log_path()
    if not path:
        print("rail log is off (PERUN_RAIL_LOG)")
        return 0
    seen = read(path)
    cutoff = time.strftime("%Y-%m-%d", time.localtime(time.time() - days * 86400))
    since = seen.get("since")
    if not since:
        print(f"unknown: nothing recorded yet in {path}")
        return 0
    if since > cutoff:
        print(f"recording since {since}, less than {days} days: a guard not listed with a date is unknown, not stale")
        for n in NAMES:
            print(f"  {n}  {seen.get(n, 'unknown')}")
        return 0
    quiet = [n for n in NAMES if seen.get(n, "") < cutoff]
    print(f"{len(quiet)} of {len(NAMES)} guards with no fire in {days} days (recording since {since})")
    for n in quiet:
        print(f"  {n}  last={seen.get(n, 'never')}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
