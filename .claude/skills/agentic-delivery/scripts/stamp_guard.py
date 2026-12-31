#!/usr/bin/env python3
# rail: owner=agentic-delivery, why=no wall-clock time written into a record file unless the session saw that time, review=2027-01-30
"""stamp_guard.py — PreToolUse(Write|Edit|MultiEdit) hook: a time stamp written into a record must have been seen, not remembered.

WHY: agents write wall-clock times into logs, ledgers, notes and changelog fragments from memory, so recorded times drift
or are invented. clock_lint.py guards tests that read the real clock; nothing guarded a time written without reading it.

Scope: tool Write, Edit or MultiEdit on a path ending .md, .log, .jsonl or .txt, except a test path (clock_lint.TEST_RE) or a
path segment containing "fixture" or "testdata" or named test, tests or __tests__ (TEST_RE alone
never matches these extensions). Anything else exits 0 with no output before any other import or file read.

New stamps = the stamps in the new text minus those in the old text, counted per stamp string (Write: old = the file's current
content, missing = empty; Edit: old_string vs new_string; MultiEdit: each edit). In .md, fenced code blocks and inline code
spans are dropped first, so an example or a schedule in backticks is not a stamp. A stamp is an ISO date-time
(YYYY-MM-DD, T or space, HH:MM, optional :SS and fraction, optional Z or +-HH[:]MM) or a time of day with a two-digit hour
(00-23:00-59, optional :SS) not touching other digits or colons, nor a dot before it or a dot and digit after it, with an
optional zone (Z, UTC, GMT, +-HH[:]MM, a 3-4 capital-letter abbreviation). A date with no time is not a stamp.

Evidence: the transcript JSONL entries with top-level type "user" only (plain-text content and tool_result blocks); never
assistant text, never an isCompactSummary entry, and never a tool_result whose own tool_use input already contains a rendering
of the stamp (so `echo 14:05` launders nothing). A stamp means one or more instants (Z/UTC/GMT/offset = that instant; an
abbreviation in time.tzname = the local offset; no zone or an unknown abbreviation = both UTC and local), each rendered as
HH:MM in UTC and in the local offset. Allowed when (a) copied: a rendering +-1 minute appears, digit-bounded, in evidence; or
(b) clock read: a rendering within +-W minutes appears in an evidence entry whose "timestamp" is within W minutes of now
(W = 10, env PERUN_STAMP_WINDOW_MIN; now = env PERUN_STAMP_NOW as ISO, else the real clock). Otherwise deny, naming the stamp:
read the clock (`date -u`) or copy the time from a tool result, then write; in .md a time that records nothing goes in backticks.

Transcript: no transcript_path in the input = exit 0 (the hook cannot check; it does not guess). transcript_path set but
unreadable = deny (fail closed). With agent_id the input's transcript_path is the PARENT's file, so the subagent's own
transcript (handback_cap._lane_transcript) is read; missing or unreadable = deny, naming the path. The file is opened only
when a new stamp exists, and only its last 16 MB is read; a line is parsed only when its raw text holds a rendering.

Output: JSON `permissionDecision: "deny"` on stdout with exit 0 (the template wraps hooks in `|| true`, which would swallow an
exit-2 block). Any other failure (bad stdin, an internal error) prints nothing and exits 0. Side effects: none (read only).
"""
import json
import os
import re
import sys

EXTS = (".md", ".log", ".jsonl", ".txt")
TAIL = 16 * 1024 * 1024
ZONE = r"(?:\s*(?P<z>Z|UTC|GMT|[A-Z]{3,4})|\s+(?P<zo>[+-]\d{2}(?::?\d{2})?))?(?![A-Za-z0-9])"
STAMP = re.compile(
    r"\d{4}-\d{2}-\d{2}[T ](?P<h1>\d{2}):(?P<m1>\d{2})(?::\d{2}(?:\.\d+)?)?(?P<z1>Z|[+-]\d{2}:?\d{2})?"
    r"|(?<![\d:.])(?P<h>[01]\d|2[0-3]):(?P<m>[0-5]\d)(?::[0-5]\d)?(?![\d:]|\.\d)" + ZONE)
FENCE = re.compile(r"(?ms)^[ \t]*(```|~~~).*?(?:^[ \t]*\1[^\n]*$|\Z)")
SPAN = re.compile(r"(`+)(?:(?!\1).)+?\1", re.S)
REASON = ("BLOCKED: this write adds the time stamp {s!r} to a record, but the session shows no tool result or message with "
          "that time ({why}). Read the clock first (`date -u`) or copy the time from a tool result, then write it; in a .md "
          "file, a time that records nothing (a schedule, an example) goes in backticks.")


def stamps(text, md):
    """Counter-style dict stamp string -> (count, wall minute-of-day, zone or None) for the stamps in `text`."""
    if md:
        text = SPAN.sub("", FENCE.sub("", text))
    out = {}
    for m in STAMP.finditer(text):
        h, mi, z = (m["h1"], m["m1"], m["z1"]) if m["h1"] else (m["h"], m["m"], m["z"] or m["zo"])
        s = m.group(0).strip()
        if s in out:
            out[s][0] += 1
        else:
            out[s] = [1, int(h) * 60 + int(mi), z]
    return out


def new_stamps(old, new, md):
    """Stamps whose count grew from `old` to `new`: {string: (wall minute, zone)}."""
    o, n = stamps(old, md), stamps(new, md)
    return {s: (v[1], v[2]) for s, v in n.items() if v[0] > o.get(s, [0])[0]}


def instants(wall, zone, loc):
    """UTC minute-of-day values the stamp can mean; `loc` is the local offset in minutes."""
    import time
    if zone is None:
        return {wall % 1440, (wall - loc) % 1440}
    if zone in ("Z", "UTC", "GMT"):
        return {wall % 1440}
    if zone[0] in "+-":
        d = zone[1:].replace(":", "")
        off = (int(d[:2]) * 60 + int(d[2:4] or 0)) * (1 if zone[0] == "+" else -1)
        return {(wall - off) % 1440}
    if zone in time.tzname:
        return {(wall - loc) % 1440}
    return {wall % 1440, (wall - loc) % 1440}


def renders(utc_set, loc, k, wall):
    """Every HH:MM within +-k minutes of the written time and of the UTC and local rendering of each instant."""
    base = {u for u in utc_set} | {(u + loc) % 1440 for u in utc_set} | {wall % 1440}
    return {"%02d:%02d" % divmod((b + d) % 1440, 60) for b in base for d in range(-k, k + 1)}


def rx(times, flags=0):
    return re.compile(r"(?<![\d:])(?:%s)(?!\d)" % "|".join(sorted(times)), flags)


def texts(entry):
    """[(tool_use_id or None, text)] for a user entry's plain text and tool_result blocks."""
    c = (entry.get("message") or {}).get("content")
    if isinstance(c, str):
        return [(None, c)]
    out = []
    for b in c if isinstance(c, list) else []:
        if not isinstance(b, dict):
            continue
        if b.get("type") == "text" and isinstance(b.get("text"), str):
            out.append((None, b["text"]))
        elif b.get("type") == "tool_result":
            r = b.get("content")
            if isinstance(r, list):
                r = "\n".join(x.get("text", "") for x in r if isinstance(x, dict) and x.get("type") == "text")
            if isinstance(r, str):
                out.append((b.get("tool_use_id"), r))
    return out


def evidence(path, union_w, union_base):
    """(records, tool_inputs): user-entry text pieces holding a rendering, and tool_use inputs holding a base rendering."""
    # ponytail: only the last TAIL bytes are read, so evidence older than that is not seen; widen TAIL if it bites.
    # ponytail: a tool result that re-reads an agent-written file counts as evidence; no provenance tracking in v1.
    recs, inputs = [], {}
    with open(path, "rb") as f:
        size = f.seek(0, 2)
        f.seek(max(0, size - TAIL))
        if size > TAIL:
            f.readline()
        for line in f:
            hit_w = union_w.search(line)
            if not hit_w:
                continue
            try:
                e = json.loads(line)
            except ValueError:
                continue
            if not isinstance(e, dict):
                continue
            if e.get("type") == "assistant" and b'"tool_use"' in line and union_base.search(line):
                c = (e.get("message") or {}).get("content")
                for b in c if isinstance(c, list) else []:
                    if isinstance(b, dict) and b.get("type") == "tool_use":
                        inputs[b.get("id")] = json.dumps(b.get("input"), ensure_ascii=False)
            elif e.get("type") == "user" and not e.get("isCompactSummary"):
                recs.extend((e.get("timestamp"), i, t) for i, t in texts(e))
    return recs, inputs


def epoch(iso):
    from datetime import datetime, timezone
    d = datetime.fromisoformat(str(iso).replace("Z", "+00:00"))
    return (d if d.tzinfo else d.replace(tzinfo=timezone.utc)).timestamp()


def seen(found, loc, now, w, recs, inputs):
    """True when the stamp's evidence is in `recs` (see module doc, (a) copied or (b) clock read)."""
    wall, zone = found
    u = instants(wall, zone, loc)
    r1, rw, rb = rx(renders(u, loc, 1, wall)), rx(renders(u, loc, w, wall)), rx(renders(u, loc, 0, wall))
    for ts, tid, text in recs:
        if tid in inputs and rb.search(inputs[tid]):
            continue
        if r1.search(text):
            return True
        try:
            if rw.search(text) and abs(epoch(ts) - now) <= w * 60:
                return True
        except (ValueError, TypeError):
            pass
    return False


def handle(data):
    """The deny reason string, or None to allow."""
    if data.get("tool_name") not in ("Write", "Edit", "MultiEdit"):
        return None
    ti = data.get("tool_input") or {}
    fp = str(ti.get("file_path") or "")
    if not fp.lower().endswith(EXTS):
        return None
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from clock_lint import TEST_RE
    norm = fp.replace(os.sep, "/")
    if TEST_RE.search(norm) or any(
            "fixture" in s.lower() or "testdata" in s.lower() or s in ("test", "tests", "__tests__") for s in norm.split("/")):
        return None
    md = fp.lower().endswith(".md")
    if data.get("tool_name") == "Write":
        p = fp if os.path.isabs(fp) else os.path.join(str(data.get("cwd") or "."), fp)
        try:
            with open(p, encoding="utf-8", errors="replace") as f:
                old = f.read()
        except OSError:
            old = ""
        pairs = [(old, str(ti.get("content") or ""))]
    else:
        es = ti.get("edits") if data["tool_name"] == "MultiEdit" else [ti]
        pairs = [(str(e.get("old_string") or ""), str(e.get("new_string") or "")) for e in es or [] if isinstance(e, dict)]
    new = {}
    for o, n in pairs:
        new.update(new_stamps(o, n, md))
    if not new:
        return None
    tp = data.get("transcript_path")
    if not tp:
        return None  # cannot check without a transcript; do not guess
    if data.get("agent_id"):
        from handback_cap import _lane_transcript
        tp = _lane_transcript(data) or tp
    import time
    loc = time.localtime().tm_gmtoff // 60
    try:
        w = float(os.environ.get("PERUN_STAMP_WINDOW_MIN") or 10)
    except ValueError:
        w = 10.0
    w = int(w)
    now = epoch(os.environ["PERUN_STAMP_NOW"]) if os.environ.get("PERUN_STAMP_NOW") else time.time()
    allr = [(instants(*v, loc), v[0]) for v in new.values()]
    union_w = re.compile(rx(set().union(*(renders(u, loc, w, wl) for u, wl in allr))).pattern.encode())
    union_b = re.compile(rx(set().union(*(renders(u, loc, 0, wl) for u, wl in allr))).pattern.encode())
    try:
        recs, inputs = evidence(tp, union_w, union_b)
    except OSError:
        return REASON.format(s=next(iter(new)), why="transcript %s is unreadable" % tp)
    for s, v in new.items():
        if not seen(v, loc, now, w, recs, inputs):
            return REASON.format(s=s, why="no copy within 1 minute, no clock read within %d minutes" % w)
    return None


def main():
    try:
        why = handle(json.load(sys.stdin))
    except Exception:  # fail open: a broken hook must never block work
        return 0
    if why:
        try:  # record that the rail fired; this never changes the verdict
            import rail_log
            rail_log.fired("stamp_guard")
        except Exception:
            pass
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                                 "permissionDecisionReason": why}}))
    return 0


# ponytail: shell redirections (`echo ... >> log`) into records are not checked in v1; add a Bash matcher if they matter.
# ponytail: only the time of day is compared, not the date; a stamp from another day with the same HH:MM passes.
if __name__ == "__main__":
    sys.exit(main())
