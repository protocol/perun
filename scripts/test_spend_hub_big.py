#!/usr/bin/env python3
"""Tests for the lean transcript read (`build_report(max_keep=)`) that lets spend_hub.py measure very large sessions.

Hermetic: every transcript is generated here with placeholder text; no real transcript or settings file is read.
"""
import json
import os
import sys
import tempfile
import tracemalloc
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / ".claude/skills/agentic-ceo/scripts"))
import spend_hub as hub  # noqa: E402
import token_report as tr  # noqa: E402

T0 = datetime(2026, 1, 1, 12, tzinfo=timezone.utc)
CUT = T0 + timedelta(hours=3)  # cuts through the session: minute 0 to 100 are over an hour before it
BIG = "x" * (tr.TOOL_RESULT_MIN_CHARS + 5000)


def line(kind, minute, spaced=True, **extra) -> str:
    """One transcript line; `spaced` picks `"type": "x"` or `"type":"x"`."""
    ts = (T0 + timedelta(minutes=minute)).strftime("%Y-%m-%dT%H:%M:%S.000Z")
    return json.dumps({"type": kind, "isSidechain": False, "timestamp": ts, **extra}, separators=(", ", ": ") if spaced else (",", ":"))


def turn(rid, minute, ctx, content, block=0, stop="tool_use", iters=(), **kw) -> str:
    usage = {"input_tokens": 100, "output_tokens": 500, "cache_read_input_tokens": ctx, "cache_creation_input_tokens": 3000}
    if iters:
        usage["iterations"] = [{"type": "message"}] + [{"type": "advisor_message", "model": m, "input_tokens": 700, "output_tokens": 70} for m in iters]
    return line("assistant", minute, requestId=rid, apiBlockIndex=block,
                message={"model": "claude-opus-5-5", "stop_reason": stop, "content": content, "usage": usage}, **kw)


def use(i, name, **inp):
    return {"type": "tool_use", "id": i, "name": name, "input": inp}


def result(i, minute, content, **kw) -> str:
    return line("user", minute, message={"role": "user", "content": [{"type": "tool_result", "tool_use_id": i, "content": content}]}, **kw)


def session(tag: str) -> list:
    """Main lines: multi-block turns, a sidechain line, two compactions, big and small results, junk, a nested consult."""
    out = ["not json {", '{"type": "assistant", "broken', line("attachment", 1, attachment={"type": "file", "text": BIG}),
           line("system", 2, subtype="compact_boundary", wraps={"type": "user"}), line("user", 3, message={"role": "user", "content": "hello"})]
    ctxs = [50_000, 190_000, 260_000, 40_000, 200_000, 300_000, 45_000, 90_000, 220_000, 230_000, 240_000, 250_000]
    for n, ctx in enumerate(ctxs):
        m, rid, tid = n * 25, f"{tag}{n}", f"{tag}-t{n}"
        name = ("Bash", "Read", "Grep")[n % 3]
        out.append(turn(rid, m, ctx, [{"type": "text", "text": "a" * (n + 1)}], 0, spaced=bool(n % 2)))
        out.append(turn(rid, m, ctx, [use(tid, name, command="true")], 1, iters=("claude-sonnet-5-6",) if n == 7 else (), spaced=bool(n % 2)))
        content = BIG if n % 2 else [{"type": "text", "text": BIG}, {"type": "text", "text": "tail"}, {"type": "image"}]
        out.append(result(tid, m + 1, content, spaced=bool(n % 3)))
        out.append(result(f"small{n}", m + 1, "short"))
    out.append(turn(f"{tag}side", 260, 1000, [{"type": "text", "text": "side"}], isSidechain=True))
    return out


def lane(tag: str, start: int, handback: bool, turns: int = 4) -> list:
    out = []
    for n in range(turns):
        tid = f"{tag}-t{n}"
        out.append(turn(f"{tag}{n}", start + n * 9, 20_000 * (n + 1), [{"type": "text", "text": "b" * (n + 3)}, use(tid, "Bash")]))
        out.append(result(tid, start + n * 9 + 1, BIG))
    if handback:
        out.append(turn(f"{tag}hb", start + turns * 9, 90_000, [use(f"{tag}-hb", "SubagentHandback", message="c" * 77)], stop="end_turn"))
    return out


def write(root: Path, rel: str, lines: list) -> str:
    f = root / rel
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text("\n".join(lines) + "\n")
    return str(f)


class TmpCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "projects"


class Parity(TmpCase):
    def test_lean_report_equals_full_report(self):
        first = write(self.root, "p/s1.jsonl", session("a"))
        write(self.root, "p/s1/subagents/agent-done.jsonl", lane("d", 200, True))
        write(self.root, "p/s1/subagents/agent-open.jsonl", lane("o", 230, False))
        write(self.root, "p/s1/subagents/agent-old.jsonl", lane("e", 0, True))  # all of it before the window
        write(self.root, "p/s1/subagents/agent-early-handback.jsonl",  # hands back long before the window, then works on
              lane("h", 0, True) + lane("late", 250, False, 2))
        write(self.root, "p/s1/subagents/workflows/wf_1/agent-w.jsonl", lane("w", 210, True))
        write(self.root, "p/s1/subagents/agent-junk.jsonl", ["not json"])
        resumed = write(self.root, "p/s2.jsonl", session("a") + session("z")[5:])  # copies s1's turns
        for since in (None, CUT):
            full_seen, lean_seen = set(), set()
            for path in (first, resumed):
                full = tr.build_report(path, since, 0, tr.DEFAULT_RATES, seen=full_seen)
                lean = tr.build_report(path, since, 0, tr.DEFAULT_RATES, seen=lean_seen, max_keep=10**9)
                for rep in (full, lean):
                    del rep["main_entries"], rep["main_span"]  # the lean read leaves out lines nothing reads
                self.assertEqual(lean, full, (since, path))
            self.assertGreater(full["main"]["raw_tokens"], 0)
        first_full = tr.build_report(first, CUT, 0)
        lanes = {s["file"]: s for s in first_full["all_subagents"]}
        self.assertNotIn("agent-old", lanes)
        self.assertEqual(lanes["agent-done"]["handback_chars"], 77)
        self.assertEqual(first_full["unusable_subagents"], ["agent-junk"])

    def test_a_file_untouched_since_the_window_is_not_read(self):
        path = write(self.root, "p/s1.jsonl", session("a"))
        os.utime(path, (T0.timestamp(), T0.timestamp()))
        with mock.patch("builtins.open", side_effect=AssertionError("read")):
            self.assertEqual(tr.read_report_entries(path, CUT, [10**9]), ([], True))


class Big(TmpCase):
    def test_bulk_of_other_lines_does_not_put_a_session_over_the_cap(self):
        other = line("attachment", 5, attachment={"text": "y" * 20_000})
        old = result("never", 0, "z" * 100_000)
        lines = [other] * 500 + [old] * 50 + [result("big", 200, "w" * 2_000_000)] + session("a")
        path = write(self.root, "p/s1.jsonl", lines)
        size, cap = os.path.getsize(path), 3_000_000
        self.assertGreater(size, 4 * cap)
        sessions = [{"session": "s1", "project": "p", "usd": 1.0}]
        tracemalloc.start()
        with mock.patch.object(tr, "load_settings", return_value=({}, {}, set(), [])), mock.patch.object(tr, "user_config_dir", return_value="/nowhere"):
            w = hub.waste(sessions, str(self.root), CUT, 5, 20, cap)
        peak = tracemalloc.get_traced_memory()[1]
        tracemalloc.stop()
        self.assertEqual((w["measured"], w["skipped_over_cap"]), (1, 0))
        self.assertLess(peak, size / 2)  # one 2 MB line is read and parsed at a time; the full read holds more than the file size

    def test_a_skipped_session_marks_no_request_as_counted(self):
        write(self.root, "p/s1.jsonl", session("a"))
        write(self.root, "p/s1/subagents/agent-b.jsonl", lane("b", 200, True))  # the cap is reached here, after the main ids were noted
        write(self.root, "p/s2.jsonl", session("a"))  # shares s1's turns
        sessions = [{"session": s, "project": "p", "usd": 1.0} for s in ("s1", "s2")]
        room = [10**9]
        tr.read_report_entries(str(self.root / "p/s2.jsonl"), None, room)
        with mock.patch.object(tr, "load_settings", return_value=({}, {}, set(), [])), mock.patch.object(tr, "user_config_dir", return_value="/nowhere"):
            w = hub.waste(sessions, str(self.root), None, 5, 20, 10**9 - room[0])
            alone = hub.waste(sessions[1:], str(self.root), None, 5, 20, 10**9)
        self.assertEqual((w["measured"], w["skipped_over_cap"]), (1, 1))
        self.assertEqual((w["levers"], w["exposure"]), (alone["levers"], alone["exposure"]))
        self.assertTrue(w["exposure"]["share"] > 0)


class Damaged(TmpCase):
    def test_one_damaged_line_does_not_end_the_report(self):
        cut = result("x", 290, BIG).encode()[:-9] + b"\xc3"  # the file ends inside a two-byte character
        for bad in (cut, result("x", 290, "caf" + BIG).encode().replace(b"caf", b"caf\xe9"), b'{"type": "user", "usage": ' + b"7" * 5000 + b"}"):
            for rel in ("p/s1.jsonl", "p/s1/subagents/agent-d.jsonl"):
                with self.subTest(bad=bad[-20:], file=rel):
                    write(self.root, "p/s1.jsonl", session("a"))
                    write(self.root, "p/s1/subagents/agent-d.jsonl", lane("d", 200, True))
                    with open(self.root / rel, "ab") as fh:
                        fh.write(bad)
                    with mock.patch.object(tr, "load_settings", return_value=({}, {}, set(), [])), mock.patch.object(tr, "user_config_dir", return_value="/nowhere"):
                        rep = hub.build(str(self.root), CUT, 5, 20, None)
                    self.assertEqual((rep["waste"]["measured"], rep["unreadable"]), (1, {"sessions": 0, "lanes": 0}))
                    self.assertGreater(rep["waste"]["subagent_share"], 0)


class Days(unittest.TestCase):
    def test_day_line_says_local_only_for_our_own_days(self):
        self.assertIn("by day (local): 2026-01-01", self.text("token_report.py"))
        self.assertIn("by day: 2026-01-01", self.text("ccusage"))  # ccusage's own day edges are not claimed
        self.assertIn("0 not measured (would need over 1 MB of memory, see --max-mb);", self.text("ccusage"))

    def text(self, source):
        rep = {"spend": {"source": source, "total_usd": 1.0, "days": [["2026-01-01", 1.0, []]], "projects": [], "models": []},
               "since": "2026-01-01", "unpriced": [], "unreadable": {"sessions": 0, "lanes": 0}, "lower_bound": False, "top": 5, "sessions": [],
               "waste": {"measured": 0, "spend_coverage": 0.0, "skipped_over_cap": 0, "max_mb": 1, "subagent_share": 0.0,
                         "already_set": [], "levers": [], "exposure": None}}
        return hub.render(rep)


if __name__ == "__main__":
    unittest.main()
