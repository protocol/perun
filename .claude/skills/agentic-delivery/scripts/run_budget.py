#!/usr/bin/env python3
# rail: owner=agentic-delivery, why=stop a whole run on a kill switch or a turn, token or wall-clock cap, review=2027-01-30
"""PreToolUse hook: stop the whole run when a kill switch is set or a budget cap is passed.

Stops (JSON on stdout, exit 0) when any of these holds:
  - the file `.perun-stop` exists at the repo root (`touch .perun-stop`);
  - env PERUN_KILL=1 (CI: `gh variable set PERUN_KILL --body 1`, passed in by the workflow);
  - turns, input-equivalent tokens or wall minutes read from `transcript_path` pass a cap in
    `.perun/run-budget.json` (`{"max_turns": 0, "max_input_equivalent": 0, "max_minutes": 0}`; 0 = off).
A missing, unreadable or malformed config (non-finite caps included), non-JSON hook input, or any other error inside
this script stops with the reason (fail closed); `install.sh` writes the
all-0 default when absent, so an interactive session is never stopped by default. With every cap 0 the
transcript is never read. Turns and input-equivalent tokens come from token_report.py (agentic-ceo), the
same weighting as the cost report, and count the main session transcript only: subagent spend is not counted. Wall
minutes run from the first turn in the transcript to now.
Limit: fail closed covers errors inside the script only. A hook the host kills at its 10 s timeout, or one that cannot
start (no python3), fails open: the host treats that as a non-blocking error and the tool call proceeds.

Output is the common hook fields `continue: false` + `stopReason`, plus a PreToolUse `permissionDecision: "deny"`
because `continue: false` alone does not block the pending tool call (https://code.claude.com/docs/en/hooks).
Edge cases: no transcript yet -> zero usage; unreadable transcript or a missing token_report with a cap set -> stop.
"""
import json
import math
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

CONFIG = ".perun/run-budget.json"
CAPS = ("max_turns", "max_input_equivalent", "max_minutes")


def _caps(root):
    """Return (caps dict, None) or (None, reason): the config must be a JSON object of non-negative numbers."""
    try:
        cfg = json.loads((root / CONFIG).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None, f"{CONFIG} is missing (run install.sh or create it with every cap 0)"
    except (OSError, ValueError) as e:
        return None, f"{CONFIG} is unreadable or malformed: {type(e).__name__}"
    bad = not isinstance(cfg, dict) or any(
        isinstance(cfg.get(k, 0), bool) or not isinstance(cfg.get(k, 0), (int, float)) or not math.isfinite(cfg.get(k, 0)) or cfg.get(k, 0) < 0 for k in CAPS)
    return (None, f"{CONFIG} is malformed: caps must be finite non-negative numbers") if bad else (cfg, None)


def _used(transcript):
    """Return (turns, input_equivalent, minutes) from the main-thread transcript."""
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "agentic-ceo/scripts"))
    import token_report as tr

    try:
        entries, _ = tr.read_usage_entries(transcript)
    except FileNotFoundError:
        return 0, 0.0, 0.0
    turns = [t for t in tr.extract_turns(entries, main=True) if not t.get("iter")]
    stamps = [t["timestamp"] for t in turns if t["timestamp"]]
    minutes = (datetime.now(timezone.utc) - stamps[0]).total_seconds() / 60 if stamps else 0.0
    return len(turns), tr.sum_turns(turns)["input_equivalent"], minutes


def check(data, env=os.environ):
    """Return the stop reason, or None to let the run continue."""
    root = Path(env.get("CLAUDE_PROJECT_DIR") or data.get("cwd") or ".")
    if env.get("PERUN_KILL") == "1":
        return "kill switch: PERUN_KILL=1"
    if (root / ".perun-stop").exists():
        return "kill switch: .perun-stop exists at the repo root"
    cfg, err = _caps(root)
    if err:
        return err
    caps = {k: cfg.get(k, 0) for k in CAPS}
    if not any(caps.values()):
        return None
    if not data.get("transcript_path"):
        return "a cap is set but the hook input has no transcript_path"
    try:
        used = dict(zip(CAPS, _used(data["transcript_path"])))
    except Exception as e:  # fail closed: a cap is set and its meter is unreadable
        return f"a cap is set but the transcript could not be read: {type(e).__name__}"
    for k in CAPS:
        if caps[k] and used[k] >= caps[k]:
            return f"budget: {k} cap {caps[k]} reached ({used[k]:.0f} used); raise it in {CONFIG}, or remove .perun-stop / PERUN_KILL"
    return None


def main():
    try:
        data = json.load(sys.stdin)
        if not isinstance(data, dict):
            raise ValueError("hook input is not a JSON object")
        reason = check(data)
    except BaseException as e:  # fail closed on any error inside the script, e.g. RecursionError on a deep-nested config
        if isinstance(e, (KeyboardInterrupt, SystemExit)):
            raise
        reason = f"run_budget.py failed ({type(e).__name__}); stopping the run"
    if reason:
        try:  # record that the rail fired; this never changes the verdict
            import rail_log
            rail_log.fired("run_budget")
        except Exception:
            pass
        print(json.dumps({"continue": False, "stopReason": reason, "hookSpecificOutput": {
            "hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": reason}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
