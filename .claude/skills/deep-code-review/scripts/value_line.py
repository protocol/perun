#!/usr/bin/env python3
# rail: owner=deep-code-review, why=one line about a finished review, with findings, time and tokens, review=2027-03-31
"""The record of a review and the weekly summary, from local records only (#2748).

The line after a review is printed only with `PERUN_VALUE_LINE=on`: no live session has shown yet that the person sees it
and the model does not. Without it a review is recorded for the card and nothing is printed.

`line(d)`: d is the Stop hook JSON. When the final message has countable severities and the turn since the last typed
prompt ran a review, it appends one record and, when switched on, returns the line to show the user; otherwise "". The session record is
opened only after the message passed, and at most its last 32 MB are read; time and tokens are left out when the
prompt lies before that. A background review counts: a task notification or host reminder does not start a new turn. `week(repo, days)`: at most six lines for this project, [] with no record.
`python3 value_line.py [--days N] [--repo DIR]` prints the weekly lines (nothing when there is nothing to say).

The record `~/.cache/perun/reviews.log` holds numbers, times and hashes, never a path or text, and nothing leaves the
computer. `PERUN_VALUE_LINE=off` switches the line, the record and the summary off. "Fixed" is not reported: no record
says that a finding was fixed. A value that cannot be read is "unknown"; a damaged record line is skipped.
"""
import hashlib
import json
import os
import re
import sys
import time
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
LOG = "~/.cache/perun/reviews.log"
SEV = ("blocker", "critical", "high", "medium", "low", "nit")
CAP_BYTES, KEEP = 200_000, 500
TAIL = 32 * 1024 * 1024  # of the session record; above it no token report either
HOST = ("Stop hook feedback", "<task-notification", "[SYSTEM NOTIFICATION", "<system-reminder")  # not typed by a person
COUNTS = re.compile(r"^\W*Counts:\W*(Blocker\b.*\d.*|Critical\b.*\d.*)$", re.M | re.I)
FINDING = re.compile(r"^\s*(?:[-*]|\d+\.)\s+`?\[[\w-]+\]`?\s+\S+:\d+\S*\s+\**(critical|high|medium|low)\b", re.M | re.I)
ROW = re.compile(r"^\|\s*F\d+\s*\|\s*\**(blocker|critical|high|medium|low|nit)\b", re.M | re.I)
# The check tool counts only as the start of a command: a grep or a commit message that names it ran nothing.
CHECKS = re.compile(r"""(?:^|[;&|(\n])\s*(?:\w+=\S*\s+)*(?:(?:bash|sh)\s+)?["']?[^\s"';|&<>]*review_checks\.sh(?=["']?(?:\s|$|[;&|)]))""")
FENCED = re.compile(r"^ {0,3}(```+|~~~+).*?(?:^ {0,3}\1[ \t]*$|\Z)", re.M | re.S)  # a report shown as an example
ASKED = re.compile(r"<command-name>/(?:perun:review|(?:perun:)?deep-code-review)</command-name>")


def off() -> bool:
    return os.environ.get("PERUN_VALUE_LINE", "").lower() in ("off", "0", "false")


def project(repo: str) -> str:
    """Hash of the project's folder; a linked git worktree counts as its main checkout."""
    p = top = os.path.realpath(repo)
    while not os.path.exists(os.path.join(p, ".git")) and os.path.dirname(p) != p:
        p = os.path.dirname(p)
    git = os.path.join(p, ".git")
    if os.path.isfile(git):
        with open(git, encoding="utf-8", errors="replace") as fh:
            m = re.match(r"gitdir: (.+?)/\.git/worktrees/", fh.read(4096))
        top = m[1] if m else p
    elif os.path.isdir(git):
        top = p
    return hashlib.sha256(os.fsencode(os.path.realpath(top))).hexdigest()[:12]


def turn(path: str):
    """(timestamp of the last typed prompt or "", whether a review ran since), from the last TAIL bytes of the session record."""
    start, ran = "", False
    with open(path, "rb") as fh:
        if os.fstat(fh.fileno()).st_size > TAIL:
            fh.seek(-TAIL, os.SEEK_END)
            fh.readline()  # the first line is cut
        for raw in fh:
            try:
                m = json.loads(raw)
                c = m["message"].get("content")
                blocks = c if isinstance(c, list) else []
                if m.get("type") == "user" and not m.get("isMeta") and not m.get("isCompactSummary"):
                    text = c if isinstance(c, str) else "\n".join(b.get("text", "") for b in blocks if b.get("type") == "text")
                    if text and not text.lstrip().startswith(HOST):
                        start, ran = m.get("timestamp") or "", bool(ASKED.search(text))
                elif m.get("type") == "assistant":
                    for b in blocks:
                        if b.get("type") != "tool_use":
                            continue
                        i, name = b.get("input") or {}, b.get("name")
                        ran = ran or (
                            name == "Skill" and str(i.get("skill", "")).endswith("deep-code-review")
                            or name == "Read" and str(i.get("file_path", "")).endswith("references/security-review-mode.md")
                            or name == "Bash" and bool(CHECKS.search(str(i.get("command", "")))))
            except (ValueError, KeyError, TypeError, AttributeError):
                continue
    return start, ran


def read_report(msg: str):
    """(findings by severity, or None when they cannot be read; number of checks listed under NOT RUN)."""
    msg = FENCED.sub("", msg)
    sev = None
    c = COUNTS.search(msg)
    if c:
        found = {k.lower(): int(n) for k, n in re.findall(r"\b(%s)\b\W{0,3}(\d+)" % "|".join(SEV), c[1], re.I)}
        sev = {k: v for k, v in found.items() if v}
    else:
        hits = [s.lower() for s in FINDING.findall(msg) or ROW.findall(msg)]
        if hits:
            sev = {k: hits.count(k) for k in set(hits)}
    skipped, inside = 0, False
    for ln in msg.splitlines():
        if re.match(r"#{1,6}\s", ln):
            inside = bool(re.match(r"#+\s+NOT RUN\b", ln, re.I))
        elif inside and re.match(r"[-*]\s+(?!none\b)[^:]+:\s*\S", ln, re.I):
            skipped += 1
    return sev, skipped


def findings(sev) -> str:
    return ", ".join(f"{sev[k]} {k}" for k in SEV if sev.get(k)) or "no findings reported"


def tokens(session: str, since) -> int:
    """Input-equivalent plus output tokens of this turn (main and subagents), through agentic-ceo's token_report; 0 = unknown."""
    try:
        sys.path.append(os.path.join(HERE, "..", "..", "agentic-ceo", "scripts"))
        import token_report as tr
        return int(tr.report_weighted_tokens(tr.build_report(session, since)))
    except Exception:
        return 0


def records(path: str) -> list:
    """The readable records; a missing file is empty, any other line is skipped."""
    out = []
    try:
        with open(path, "rb") as fh:
            data = fh.read(CAP_BYTES * 2)
    except OSError:
        return out
    for raw in data.splitlines():
        try:
            r = json.loads(raw)
            if (isinstance(r["t"], int) and isinstance(r["p"], str) and isinstance(r["k"], str) and isinstance(r["skipped"], int)
                    and (r["sev"] is None or all(k in SEV and isinstance(v, int) for k, v in r["sev"].items()))):
                out.append(r)
        except (ValueError, KeyError, TypeError, AttributeError):
            pass
    return out


def line(d: dict) -> str:
    """Record the review that just ended and return its line, or "". Each turn is recorded and shown once."""
    tp, msg = d.get("transcript_path"), d.get("last_assistant_message")
    path = os.path.expanduser(LOG)
    if off() or path.startswith("~") or not (isinstance(msg, str) and isinstance(tp, str) and os.path.isfile(tp)):
        return ""
    sev, skipped = read_report(msg)
    if sev is None:  # nothing to count: not a review's report
        return ""
    start, ran = turn(tp)
    if not ran:
        return ""
    key = hashlib.sha256(f"{d.get('session_id')} {start or msg}".encode()).hexdigest()[:12]
    old, now, here = records(path), int(time.time()), project(d.get("cwd") or ".")
    if any(r["k"] == key for r in old):
        return ""
    try:
        since = datetime.fromisoformat(start.replace("Z", "+00:00")).astimezone(timezone.utc)
    except ValueError:
        since = None
    secs = max(0, now - int(since.timestamp())) if since else 0
    tok = tokens(tp, since) if since and os.path.getsize(tp) <= TAIL else 0
    rec = {"t": now, "p": here, "k": key, "sev": sev, "skipped": skipped, "secs": secs, "tokens": tok}
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "ab") as fh:
        fh.write(("\n" + json.dumps(rec)).encode())  # leading newline: a half-written line cannot swallow this one
        size = fh.tell()
    if size > CAP_BYTES:
        tmp = f"{path}.{os.getpid()}"
        with open(tmp, "w", encoding="utf-8") as fh:
            fh.write("".join("\n" + json.dumps(r) for r in records(path)[-KEEP:]))
        os.replace(tmp, path)
    parts = [findings(sev)]
    if skipped:
        parts.append(f"{skipped} check{'s' * (skipped > 1)} not run")
    if since:
        spent = f"this turn: {max(1, round(secs / 60))} min"
        parts.append(spent + (f", {tok // 1000}k tokens (cache reads count a tenth)" if tok >= 1000 else ""))
    if os.environ.get("PERUN_VALUE_LINE", "").lower() not in ("on", "1", "true"):
        return ""
    first = not any(r["p"] == here and r["t"] > now - 7 * 86400 for r in old)
    return "Perun review: " + "; ".join(parts) + "." + (" Week: /perun:perun" if first else "")


def guards(here: str, days: int) -> dict:
    """{guard: [stopped, said]} for this project from rail_log's count file; {} when it is absent or off."""
    try:
        sys.path.append(os.path.join(HERE, "..", "..", "agentic-delivery", "scripts"))
        import rail_log
        path = rail_log.log_path()
        with open(rail_log.count_path(path), encoding="utf-8", errors="replace") as fh:
            text = fh.read(rail_log.CAP_BYTES * 2)
    except (ImportError, AttributeError, OSError):
        return {}
    first = time.strftime("%Y-%m-%d", time.localtime(time.time() - days * 86400))
    last, out = time.strftime("%Y-%m-%d"), {}
    for m in map(rail_log.COUNT.fullmatch, text.splitlines()) if path else ():
        if m and m[4] == here and first < m[1] <= last and m[2] in rail_log.NAMES:
            out.setdefault(m[2], [0, 0])[m[3] == "said"] += 1
    return out


def week(repo: str = ".", days: int = 7) -> list:
    """At most six lines about this project's last `days` days; [] when there is no record or the line is off."""
    if off():
        return []
    here, now = project(repo), time.time()
    rows = [r for r in records(os.path.expanduser(LOG)) if r["p"] == here and now - days * 86400 < r["t"] <= now]
    fired = guards(here, days)
    if not rows and not fired:
        return []
    out = [f"Perun in this project, last {days} days:"]
    if rows:
        read = [r["sev"] for r in rows if r["sev"] is not None]
        total = {k: sum(s.get(k, 0) for s in read) for k in SEV}
        out.append(f"Reviews recorded: {len(rows)}; numbers read in {len(read)}.")
        if read:
            out.append(f"Found: {findings(total)}.")
        skipped = sum(r["skipped"] for r in rows)
        if skipped:
            out.append(f"Not checked: {skipped} check runs listed under NOT RUN.")
    if fired:
        top = sorted(fired, key=lambda n: -sum(fired[n]))[:3]
        out.append(f"Guards: stopped {sum(v[0] for v in fired.values())}, said {sum(v[1] for v in fired.values())} (most: {', '.join(top)}).")
    return out


def main(argv: list) -> int:
    days = int(argv[argv.index("--days") + 1]) if "--days" in argv else 7
    repo = argv[argv.index("--repo") + 1] if "--repo" in argv else "."
    print("".join(ln + "\n" for ln in week(repo, days)), end="")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
