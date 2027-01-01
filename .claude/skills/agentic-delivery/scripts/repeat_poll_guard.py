#!/usr/bin/env python3
# rail: owner=agentic-delivery, why=nudge when the same command runs more than 3 times in a session, review=2027-01-30
"""PreToolUse(Bash) hook: nudge when the same command runs more than 3 times in one session.

A poll loop (`sleep 30; gh pr checks`, a watchdog call, a status snippet) re-reads the whole cached context on every
turn; in one heavy-use audit 4,730 repeated Bash calls cost about a tenth of all cache-read tokens. Reads the hook JSON
on stdin (`session_id`, `tool_input.command`), normalizes the command (whitespace collapsed) and counts a hash of all of it
(sha256, first 16 hex characters; no command text is stored) per session in `$XDG_CACHE_HOME/perun/repeat-poll/<session>.json` (default `~/.cache`) and, on the
`REPEAT_POLL_MAX + 1`-th run (default 3, so the 4th) and every 10th run after that, prints PreToolUse
`hookSpecificOutput.additionalContext` telling the agent to start one detached job that writes a done-marker and to act
on its completion notice instead.

It also advises, once per session and kind, when the MAIN session starts a wait in the foreground: `sleep` of 60 s or
more, `gh run watch`, `gh pr checks --watch`, a `while`/`until` loop that sleeps, or `tail -f`. Silent for a helper (hook
input has `agent_id`; a helper must stay in the foreground, see references/verification-handback.md), for
`PERUN_ROLE=off`, with `run_in_background`, for a part under `timeout`, for a `while read` loop, and for a command that puts anything in the background with `&`.

ADVISES ONLY: it always exits 0 and never blocks. Commands under 15 characters (`ls`, `git status`) are not counted.
Unparseable stdin, a non-Bash tool, a missing session id or an unwritable cache dir -> silent exit 0. Side effects: one
small JSON file per session; files older than 7 days are deleted on write.
Known limit: the same poll written with a different counter or timestamp counts as different commands.
"""
import hashlib
import json
import os
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

WAIT_MSG = (
    "This waits in the foreground ({kind}). Run it in the background (run_in_background; you are told when it ends) "
    "and take the next item."
)

MSG = (
    "This exact command has run {n} times this session. Re-polling re-reads the whole context each turn. "
    "Start ONE detached job (`nohup CMD >log 2>&1 & disown`, or run_in_background) that writes a done-marker, "
    "then act on its completion notice instead of polling."
)


def wait_kind(command):
    """The kind of foreground wait `command` starts ("sleep", "gh run watch", "gh pr checks --watch", "while/sleep loop",
    "tail -f"), else None. None too when any part is put in the background with `&`, or the line does not parse. A part
    under `timeout` is bounded and a `while read` loop reads its input, so neither counts."""
    if not re.search("sleep|watch|tail", command):  # every kind names one of these; parsing a very long line is slow
        return None
    try:
        from heavy_gate import _split, strip_wrappers
        parts = _split(command, ":[]{}+%*$?")
    except (ImportError, ValueError):
        return None
    if any(re.search(r"(?<![&>|])&(?![&>])", after) for _, _, after in parts):
        return None
    loop = False
    for raw, _, _ in parts:
        loop = loop or raw[:1] == ["until"] or (raw[:1] == ["while"] and "read" not in raw)
        t = strip_wrappers(raw)
        if not t or {"timeout", "gtimeout"} & {os.path.basename(a) for a in raw[:len(raw) - len(t)]}:
            continue
        if t[0] == "sleep":
            if loop:
                return "while/sleep loop"
            waits = [re.fullmatch(r"(\d+(?:\.\d+)?)([smhd]?)", a) for a in t[1:]]
            if sum(float(m[1]) * {"m": 60, "h": 3600, "d": 86400}.get(m[2], 1) for m in waits if m) >= 60:
                return "sleep"
        if t[:3] == ["gh", "run", "watch"]:
            return "gh run watch"
        if t[:3] == ["gh", "pr", "checks"] and "--watch" in t:
            return "gh pr checks --watch"
        if t[0] == "tail" and any(a.startswith("--follow") or re.fullmatch(r"-[a-zA-Z0-9]*[fF]", a) for a in t[1:]):
            return "tail -f"
    return None


def main():
    try:
        data = json.load(sys.stdin)
        cmd = (data.get("tool_input") or {}).get("command")
        cmd = cmd if isinstance(cmd, str) else ""
        sid = re.sub(r"[^\w.-]", "_", str(data.get("session_id") or ""))
    except (ValueError, AttributeError):
        return 0
    norm = re.sub(r"\s+", " ", cmd.strip())
    if data.get("tool_name", "Bash") != "Bash" or not sid:
        return 0
    main_session = not data.get("agent_id") and os.environ.get("PERUN_ROLE") != "off"
    kind = wait_kind(cmd) if main_session and not data["tool_input"].get("run_in_background") else None
    if len(norm) < 15 and not kind:
        return 0
    key = hashlib.sha256(norm.encode("utf-8", "surrogatepass")).hexdigest()[:16]
    try:
        d = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "perun" / "repeat-poll"
        d.mkdir(parents=True, exist_ok=True)
        f = d / f"{sid}.json"
        try:
            counts = {k: v for k, v in json.loads(f.read_text()).items() if re.fullmatch("[0-9a-f]{16}", k)}  # an older version stored the text
        except (AttributeError, OSError, ValueError):
            counts = {}
        n = 0
        if len(norm) >= 15:
            counts[key] = n = counts.get(key, 0) + 1
        said = hashlib.sha256(f"wait:{kind}".encode()).hexdigest()[:16]
        if kind and said in counts:
            kind = None
        elif kind:
            counts[said] = 1
        f.write_text(json.dumps(counts))
        for old in d.glob("*.json"):
            if time.time() - old.stat().st_mtime > 7 * 86400:
                old.unlink(missing_ok=True)
    except OSError:
        return 0
    cap = int(os.environ.get("REPEAT_POLL_MAX", "3") or 3)
    notes = [WAIT_MSG.format(kind=kind)] if kind else []
    if n > cap and (n - cap - 1) % 10 == 0:
        notes.append(MSG.format(n=n))
    if notes:
        try:  # record that the rail fired; this never changes the verdict
            import rail_log
            rail_log.fired("repeat_poll_guard", "said")
        except Exception:
            pass
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "additionalContext": " ".join(notes)}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
