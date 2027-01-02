#!/usr/bin/env python3
"""value_line.py (#2748) with made-up records: empty, one review, a week, a damaged file, two projects.

Run: python3 scripts/test_value_line.py
"""
import json
import os
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GATE = ROOT / ".claude/skills/deep-code-review/scripts/audit_report_gate.py"
LINE = ROOT / ".claude/skills/deep-code-review/scripts/value_line.py"
RAIL = ROOT / ".claude/skills/agentic-delivery/scripts/rail_log.py"
CARD = ROOT / ".claude/skills/agentic-ceo/scripts/weekly_receipt.py"
REPORT = """# Code Review - demo (DIFF, base main)
Counts: Blocker 0 \u00b7 Critical 0 \u00b7 High 1 \u00b7 Medium 2 \u00b7 Low 0 \u00b7 Nit 0
## NOT RUN
- trivy: not installed
- none
"""
passed = failed = 0


def check(name, ok, got=""):
    global passed, failed
    passed, failed = passed + bool(ok), failed + (not ok)
    if not ok:
        print(f"FAIL: {name}: {got!r}")


with tempfile.TemporaryDirectory() as tmp:
    t = Path(tmp)
    home, one, two = t / "home", t / "secret-one", t / "two"
    for d in (home, one / ".git", two / ".git"):
        d.mkdir(parents=True)
    env = {k: v for k, v in os.environ.items() if not k.startswith(("PERUN_", "CLAUDE_"))}
    env.update(HOME=str(home), PYTHONDONTWRITEBYTECODE="1", PERUN_VALUE_LINE="on")
    log = home / ".cache/perun/reviews.log"

    def run(script, *args, stdin="", **extra):
        r = subprocess.run([sys.executable, str(script), *args], input=stdin, capture_output=True, text=True, env={**env, **extra})
        check(f"{script.name} exits 0", r.returncode == 0, r.stderr)
        return r.stdout

    def stop(repo, session, msg=REPORT, tool=("Bash", {"command": "bash x/review_checks.sh --short"}), later=(), **extra):
        now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        rows = [{"type": "user", "timestamp": now, "message": {"content": "review this"}},
                {"type": "assistant", "timestamp": now, "message": {"id": "m1", "model": "claude-sonnet-5", "usage": {"input_tokens": 4000, "output_tokens": 2000},
                                                                   "content": [{"type": "tool_use", "name": tool[0], "input": tool[1]}]}}, *later]
        tp = t / f"{session}.jsonl"
        tp.write_text("".join(json.dumps(r) + "\n" for r in rows))
        out = run(GATE, stdin=json.dumps({"session_id": session, "transcript_path": str(tp), "cwd": str(repo), "last_assistant_message": msg}), **extra)
        return json.loads(out)["systemMessage"] if out else ""

    def week(repo, *args, **extra):
        return run(LINE, "--repo", str(repo), *args, **extra).splitlines()

    check("empty record says nothing", week(one) == [])
    check("no review, no line", stop(one, "s0", tool=("Bash", {"command": "ls"})) == "" and not log.exists())
    check("switched off: no line, no record", stop(one, "s0", PERUN_VALUE_LINE="off") == "" and not log.exists())
    check("not switched on: recorded for the card, no line", stop(one, "q", PERUN_VALUE_LINE="") == "" and log.exists())
    log.write_text("")
    check("a review still running prints nothing", stop(one, "s0", msg="Started in the background.") == "")
    got = stop(one, "s1")
    check("one review", got.startswith("Perun review: 1 high, 2 medium; 1 check not run; this turn: 1 min, ") and got.endswith("Week: /perun:perun"), got)
    check("tokens shown", "k tokens" in got, got)
    check("short and private", len(got) < 160 and "secret-one" not in got and "review_checks" not in got, got)
    check("the same turn only once", stop(one, "s1") == "")
    notice = {"type": "user", "message": {"content": "<task-notification>done</task-notification>"}}
    got = stop(one, "s2", later=[notice])
    check("background review, and the week hint only once", got.startswith("Perun review: 1 high") and "Week:" not in got, got)
    check("not under a later command", stop(one, "s3", later=[{"type": "user", "message": {"content": "list files"}}]) == "")
    seen = log.read_text()
    skill = ("Read", {"file_path": "x/references/security-review-mode.md"})
    got = stop(one, "s4", msg="## Findings\nTwo things look wrong. " + "x" * 500, tool=skill)
    check("no counted severity: no line, no record", got == "" and log.read_text() == seen, got)
    for prefix in ("[SYSTEM NOTIFICATION - NOT USER INPUT]", "<system-reminder>\nx\n</system-reminder>"):
        got = stop(one, "s4" + prefix[1], later=[{"type": "user", "timestamp": "2020-01-01T00:00:00Z", "message": {"content": prefix}}])
        check("a host message starts no turn: " + prefix[:8], got.startswith("Perun review: 1 high") and "this turn: 1 min" in got, got)
        log.write_text(seen)
    earlier = datetime.fromtimestamp(time.time() - 300, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    older = {"type": "assistant", "timestamp": "2020-01-01T00:00:00Z", "message": {"id": "m0", "model": "claude-sonnet-5", "content": [],
                                              "usage": {"input_tokens": 900000, "output_tokens": 900000}}}
    asked = [older, {"type": "user", "timestamp": earlier, "message": {"content": "review again"}},
             {"type": "assistant", "timestamp": earlier, "message": {"content": [{"type": "tool_use", "name": "Bash", "input": {"command": "cd x && .claude/skills/deep-code-review/scripts/review_checks.sh --full"}}]}}]
    got = stop(one, "time", later=asked)
    check("time of this turn, script named without bash", "this turn: 5 min" in got, got)
    check("tokens of this turn only", "k tokens" not in got or int(got.split("k tokens")[0].rsplit(" ", 1)[1]) < 100, got)
    log.write_text(seen)
    for name, cmd in (("grep", "grep -n x scripts/review_checks.sh"), ("commit", 'git commit -m "run bash x/review_checks.sh first"'),
                      ("cat", "cat x/review_checks.sh")):
        got = stop(one, name, tool=("Bash", {"command": cmd}))
        check("naming the script is no review: " + name, got == "" and log.read_text() == seen, got)
    got = stop(one, "skill-read", tool=("Read", {"file_path": "x/deep-code-review/SKILL.md"}))
    check("reading SKILL.md is no review", got == "" and log.read_text() == seen, got)
    got = stop(one, "example", msg="A report looks like this:\n\n```\n" + REPORT + "```\n")
    check("an example report is no review", got == "" and log.read_text() == seen, got)
    got = stop(one, "long", msg="Here is what I changed. " + "x" * 900)
    check("no line under a longer answer", got == "" and log.read_text() == seen, got)
    used = {"type": "assistant", "timestamp": "2099-01-01T00:00:00Z", "message": {"id": "m2", "model": "claude-sonnet-5", "content": [],
                                              "usage": {"input_tokens": 1000, "output_tokens": 1000, "cache_read_input_tokens": 100000}}}
    got = stop(one, "k1", later=[used])
    check("known usage, cache reads a tenth", "18k tokens (cache reads count a tenth)" in got, got)
    log.write_text(seen)
    filler = {"type": "progress", "pad": "x" * 1_000_000}
    got = stop(one, "big", later=[filler] * 34)
    check("prompt outside the last 32 MB: no time, no tokens", got == "" or ("min" not in got and "tokens" not in got), got)
    big = t / "big.jsonl"
    with big.open("a") as fh:
        fh.write(json.dumps({"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Bash", "input": {"command": "bash x/review_checks.sh"}}]}}) + "\n")
    out = run(GATE, stdin=json.dumps({"session_id": "big2", "transcript_path": str(big), "cwd": str(one), "last_assistant_message": REPORT}))
    got = json.loads(out)["systemMessage"] if out else ""
    check("review in the tail: line without time and tokens", got.startswith("Perun review: 1 high") and "min" not in got and "tokens" not in got, got)
    log.write_text(seen)
    big.write_text("")
    check("the record is not opened for other answers", "Perun" not in stop(one, "s4", msg="Done."))
    got = stop(two, "s5", msg="## Verdict\nCounts: Blocker 0 \u00b7 Critical 0 \u00b7 High 0 \u00b7 Medium 0 \u00b7 Low 0 \u00b7 Nit 0")
    check("zero only when the report says zero", got.startswith("Perun review: no findings reported;"), got)
    got = stop(two, "s6", msg="## Findings\n- [xss] a/b.js:3 high: x\n- [csrf] a/c.js:9 low: y", tool=("Skill", {"skill": "perun:deep-code-review"}))
    check("whole-project finding lines", got.startswith("Perun review: 1 high, 1 low;"), got)
    check("record holds no path or text", "secret-one" not in log.read_text() and "demo" not in log.read_text())

    for repo, guard in ((one, "privacy_guard"), (one, "privacy_guard"), (two, "heavy_gate")):
        subprocess.run([sys.executable, "-c", f"import sys; sys.path.insert(0, {str(RAIL.parent)!r}); import rail_log; rail_log.fired({guard!r})"],
                       env={**env, "CLAUDE_PROJECT_DIR": str(repo)}, check=True)
    with log.open("a") as fh:
        fh.write('\nnot json\n{"t": 1}\n{"t": "x", "p": 1}\n\x00\x00\n{"half')
    got = week(one)
    check("week of one project, damaged lines skipped", got == [
        "Perun in this project, last 7 days:", "Reviews recorded: 2; numbers read in 2.", "Found: 2 high, 4 medium.",
        "Not checked: 2 check runs listed under NOT RUN.", "Guards: stopped 2, said 0 (most: privacy_guard)."], got)
    got = week(two)
    check("the other project does not mix", got[1:] == ["Reviews recorded: 2; numbers read in 2.", "Found: 1 high, 1 low.",
                                                        "Guards: stopped 1, said 0 (most: heavy_gate)."], got)
    stop(one, "s7")
    check("a damaged tail does not eat the next record", week(one)[1] == "Reviews recorded: 3; numbers read in 3.", week(one))
    old = json.loads(log.read_text().splitlines()[1])
    old.update(t=int(time.time()) - 30 * 86400, k="old")
    log.write_text(log.read_text() + "\n" + json.dumps(old))
    check("older than the week is left out", week(one)[1].startswith("Reviews recorded: 3;"), week(one))
    check("week off", week(one, PERUN_VALUE_LINE="off") == [])
    card = run(CARD, "--repo", str(one))
    check("card shows the record", "Found: 2 high" in card or "Found: 3 high" in card, card)
    check("card does not contradict itself", "Review findings:" not in card, card)

print(f"Tests: {passed}/{passed + failed}")
sys.exit(1 if failed else 0)
