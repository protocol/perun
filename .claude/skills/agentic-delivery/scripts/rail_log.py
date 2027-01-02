#!/usr/bin/env python3
"""Log guard fires.

Records when each guard stopped or advised, so a stale or noisy guard can be found (#1592).

`fired(name, kind)` writes two local files and nothing else; nothing leaves the computer:
`~/.cache/perun/rail-fire.log` holds one `YYYY-MM-DD <guard>` line per guard (the last day it fired) plus one
`YYYY-MM-DD since` line saying when recording started, and `rail-count.log` beside it holds one
`YYYY-MM-DD <guard> stopped|said [project hash]` line per fire, cut back to the newest 1000 lines before it reaches 2000.
Never a command, path or text. `PERUN_RAIL_LOG=off` turns both off; any other value is the path of the first
file. It never raises and never prints, so it cannot change a guard's verdict. Two guards writing at the same
instant can lose a line, so counts are a lower bound.

    python3 rail_log.py [--days N]   # per guard: stopped and said counts, and the quiet ones (default 30 days)
"""
import os
import re
import sys
import time  # not datetime: this runs inside a guard, and `time` costs nothing to import

NAMES = ("audit_report_gate", "bypass_guard", "ceo_altitude_guard", "comms_guard", "context_nudge", "decision_gate", "destructive_guard",
         "finding_guard", "flow_alarm", "freeze_hook", "handback_cap", "heavy_gate", "landing_watchdog", "lane_cap",
         "lane_cwd_guard", "lane_resume_nudge", "outcome_claim_guard", "pipe_mask_guard", "privacy_guard",
         "repeat_poll_guard", "reply_cap", "run_budget", "stall_guard", "stamp_guard", "subagent_brief_lint")
LINE = re.compile(r"(\d{4}-\d{2}-\d{2}) ([a-z_]{1,40})")
COUNT = re.compile(r"(\d{4}-\d{2}-\d{2}) ([a-z_]{1,40}) (stopped|said)(?: ([0-9a-f]{12}))?")
CAP_BYTES, KEEP = 48_000, 1000  # the shortest real line is 25 bytes, so the count file stays under 2000 lines


def log_path() -> str:
    """The log file, or "" when recording is switched off."""
    p = os.environ.get("PERUN_RAIL_LOG", "")
    p = "" if p.lower() in ("off", "0", "false") else os.path.expanduser(p or "~/.cache/perun/rail-fire.log")
    return "" if p.startswith("~") else p  # no home to expand: record nothing rather than write into the project


def count_path(path: str) -> str:
    """The one-line-per-fire file that sits beside the log at `path`."""
    return os.path.join(os.path.dirname(path) or ".", "rail-count.log")


def read(path: str) -> dict:
    """`{name: day}` from the log; a missing file is empty and any other line is ignored. Reads at most 64 KB."""
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            return {m[2]: m[1] for m in map(LINE.fullmatch, fh.read(65536).splitlines()) if m}
    except FileNotFoundError:
        return {}


def _append(log: str, line: str) -> None:
    """Add one line; past CAP_BYTES keep only the newest KEEP lines."""
    with open(log, "ab") as fh:
        fh.write(line.encode())
        size = fh.tell()
    if size > CAP_BYTES:
        with open(log, "rb") as fh:
            tail = fh.read().splitlines(True)[-KEEP:]
        with open(f"{log}.{os.getpid()}", "wb") as fh:
            fh.write(b"".join(tail))
        os.replace(f"{log}.{os.getpid()}", log)


def _project() -> str:
    """" <hash>" of CLAUDE_PROJECT_DIR as value_line.project() computes it, or "" when it cannot be told."""
    repo = os.environ.get("CLAUDE_PROJECT_DIR")
    if not repo:
        return ""
    try:
        here = os.path.dirname(os.path.abspath(__file__))
        # Only from a skill's own scripts folder: elsewhere the same path could name any file in the home folder.
        if os.path.basename(here) != "scripts" or not os.path.isfile(os.path.join(here, "..", "SKILL.md")):
            return ""
        sys.path.append(os.path.join(here, "..", "..", "deep-code-review", "scripts"))
        import value_line
        return " " + value_line.project(repo)
    except Exception:
        return ""


def fired(name: str, kind: str = "stopped") -> None:
    """Note that `name` stopped or said something today; every failure is swallowed. A `--selftest` is not a fire."""
    try:
        path, today = log_path(), time.strftime("%Y-%m-%d")
        if not path or "--selftest" in sys.argv:
            return
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        try:  # the count is optional: its failure must not cost the last-fired day below
            _append(count_path(path), f"{today} {name} {kind}{_project()}\n")
        except Exception:
            pass
        seen = read(path)
        if seen.get(name) == today:
            return
        seen.setdefault("since", today)
        seen[name] = today
        tmp = f"{path}.{os.getpid()}"
        # ponytail: no lock; two guards firing in the same instant can drop one line, which its next fire restores
        with open(tmp, "w", encoding="utf-8") as fh:
            fh.write("".join(f"{d} {n}\n" for n, d in sorted(seen.items())))
        os.replace(tmp, path)
    except Exception:
        pass


def main(argv: list) -> int:
    """Per guard: stopped and said counts of the last `--days N` (default 30), then the guards with no fire."""
    days = int(argv[argv.index("--days") + 1]) if "--days" in argv else 30
    path = log_path()
    if not path:
        print("rail log is off (PERUN_RAIL_LOG)")
        return 0
    seen = read(path)
    today = time.strftime("%Y-%m-%d")
    cutoff = time.strftime("%Y-%m-%d", time.localtime(time.time() - days * 86400))
    since = seen.get("since")
    if not since:
        print(f"unknown: nothing recorded yet in {path}")
        return 0
    try:
        with open(count_path(path), encoding="utf-8", errors="replace") as fh:
            rows = [m.groups() for m in map(COUNT.fullmatch, fh.read(CAP_BYTES * 2).splitlines()) if m]
    except OSError:
        rows = []
    if rows:
        print(f"counted since {max(min(r[0] for r in rows), cutoff)} in {count_path(path)}:")
    recent = [r[1:3] for r in rows if cutoff <= r[0] <= today]
    for n in sorted({r[0] for r in recent}, key=lambda n: -sum(r[0] == n for r in recent)):
        print(f"  {n}  stopped {recent.count((n, 'stopped'))}  said {recent.count((n, 'said'))}")
    ahead = sum(r[0] > today for r in rows)
    if ahead:
        print(f"{ahead} lines are dated after today (the clock changed) and are not counted")
    young = since > cutoff
    quiet = [n for n in NAMES if seen.get(n, "") < cutoff]
    if young:
        print(f"recording since {since}, less than {days} days: a guard without a date is unknown, not stale")
    else:
        print(f"{len(quiet)} of {len(NAMES)} guards with no fire in {days} days (recording since {since})")
    for n in quiet:
        print(f"  {n}  last={seen.get(n, 'unknown' if young else 'never')}")
    print("Never firing alone is no reason to remove a guard: it may guard a rare case or not be switched on here.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
