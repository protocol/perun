"""stamp_guard.py denies a time stamp written into a record unless the session saw that time (copied or clock read)."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HOOK = ROOT / ".claude/skills/agentic-delivery/scripts/stamp_guard.py"
TEMPLATE = ROOT / ".claude/skills/agentic-delivery/templates/operating-layer.settings.json"
NOW = "2026-03-04T10:30:00Z"


def user(ts, content):
    return {"type": "user", "timestamp": ts, "message": {"role": "user", "content": content}}


def result(ts, text, tid="toolu_1"):
    return user(ts, [{"type": "tool_result", "tool_use_id": tid, "content": text}])


def call(ts, command, tid="toolu_1"):
    return {"type": "assistant", "timestamp": ts, "message": {"role": "assistant", "content": [
        {"type": "tool_use", "id": tid, "name": "Bash", "input": {"command": command}}]}}


class StampGuard(unittest.TestCase):
    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        self.dir = Path(self._t.name)

    def tearDown(self):
        self._t.cleanup()

    def transcript(self, entries, name="session.jsonl"):
        p = self.dir / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("".join(json.dumps(e) + "\n" for e in entries))
        return str(p)

    def env(self, tz="UTC"):
        e = {k: v for k, v in os.environ.items() if not k.startswith("PERUN_STAMP")}
        return {**e, "TZ": tz, "PERUN_STAMP_NOW": NOW, "PERUN_WAIT_LEDGER": str(self.dir / "wait.ledger")}

    def payload(self, text, tp, path="notes.md", **extra):
        p = {"tool_name": "Write", "cwd": str(self.dir), "tool_input": {"file_path": str(self.dir / path), "content": text}}
        if tp is not None:
            p["transcript_path"] = tp
        return {**p, **extra}

    def run_hook(self, payload, tz="UTC"):
        r = subprocess.run([sys.executable, "-I", str(HOOK)], input=json.dumps(payload), capture_output=True,
                           text=True, env=self.env(tz), timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        return bool(r.stdout) and json.loads(r.stdout)["hookSpecificOutput"]["permissionDecision"] == "deny"

    def test_1_no_clock_read_denies(self):
        tp = self.transcript([user("2026-03-04T10:00:00.000Z", "hello")])
        self.assertTrue(self.run_hook(self.payload("- 10:35 did x\n", tp)))

    def test_2_clock_read_in_window_allows(self):
        tp = self.transcript([call("2026-03-04T10:29:30Z", "date -u"),
                              result("2026-03-04T10:29:31Z", "Wed Mar  4 10:29:30 UTC 2026")])
        self.assertFalse(self.run_hook(self.payload("- 10:35 did x\n", tp)))

    def test_3_copied_from_old_result_allows(self):
        tp = self.transcript([call("2026-03-04T08:15:00Z", "make"), result("2026-03-04T08:15:01Z", "built at 08:15:00")])
        self.assertFalse(self.run_hook(self.payload("built 2026-03-04T08:15:00Z\n", tp)))

    def test_4_out_of_scope_paths_allow(self):
        tp = self.transcript([user("2026-03-04T10:00:00Z", "hello")])
        for path in ("a.py", "fixtures/n.md", "x/testdata/n.md", "tests/test_n.txt"):
            self.assertFalse(self.run_hook(self.payload("t = '10:35'\n", tp, path)), path)
        self.assertFalse(self.run_hook(self.payload("```\nat 10:35\n```\nrun `10:36` daily\n", tp)))

    def test_5_time_only_from_own_command_denies(self):
        tp = self.transcript([call("2026-03-04T10:29:00Z", "echo 10:29"), result("2026-03-04T10:29:01Z", "10:29")])
        self.assertTrue(self.run_hook(self.payload("- 10:29 did x\n", tp)))

    def test_6_compact_summary_and_assistant_text_deny(self):
        s = user("2026-03-04T10:29:00Z", "it was 10:29")
        s["isCompactSummary"] = True
        a = {"type": "assistant", "timestamp": "2026-03-04T10:29:00Z",
             "message": {"role": "assistant", "content": [{"type": "text", "text": "now 10:29"}]}}
        self.assertTrue(self.run_hook(self.payload("- 10:29 x\n", self.transcript([s, a]))))

    def test_7_zone_abbreviation_maps_to_local_offset(self):
        tp = self.transcript([call("2026-03-03T09:00:00Z", "make"), result("2026-03-03T09:00:01Z", "done 14:10Z")])
        self.assertFalse(self.run_hook(self.payload("- 15:10 CET did x\n", tp), tz="CET-1"))

    def test_8_stamp_already_in_old_text_allows(self):
        tp = self.transcript([user("2026-03-04T10:00:00Z", "hello")])
        f = self.dir / "old.md"
        f.write_text("- 09:00 first\n")
        self.assertFalse(self.run_hook(self.payload("- 09:00 first\n- plain\n", tp, "old.md")))
        edit = {"tool_name": "Edit", "transcript_path": tp, "tool_input": {
            "file_path": str(f), "old_string": "- 09:00 first", "new_string": "- 09:00 first (edited)"}}
        self.assertFalse(self.run_hook(edit))
        edit["tool_input"]["new_string"] = "- 09:00 first 09:00"
        self.assertTrue(self.run_hook(edit))
        multi = {"tool_name": "MultiEdit", "transcript_path": tp, "tool_input": {"file_path": str(f), "edits": [
            {"old_string": "first", "new_string": "second"}, {"old_string": "x", "new_string": "at 11:11"}]}}
        self.assertTrue(self.run_hook(multi))

    def test_9_stale_clock_read_denies(self):
        tp = self.transcript([call("2026-03-04T09:50:00Z", "date -u"), result("2026-03-04T09:50:01Z", "09:50:00 UTC")])
        self.assertTrue(self.run_hook(self.payload("- 09:52 x\n", tp)))

    def test_10_missing_and_unreadable_transcript(self):
        self.assertFalse(self.run_hook(self.payload("- 10:35 x\n", None)))
        self.assertTrue(self.run_hook(self.payload("- 10:35 x\n", str(self.dir / "absent.jsonl"))))

    def test_11_only_the_tail_is_read(self):
        filler = user("2026-03-04T10:00:00Z", "a" * 1000)
        n = 20 * 1024 * 1024 // 1000
        clock = [call("2026-03-04T10:29:30Z", "date -u"), result("2026-03-04T10:29:31Z", "10:29:30 UTC")]
        early = self.dir / "early.jsonl"
        late = self.dir / "late.jsonl"
        line = (json.dumps(filler) + "\n") * n
        early.write_text("".join(json.dumps(e) + "\n" for e in clock) + line)
        late.write_text(line + "".join(json.dumps(e) + "\n" for e in clock))
        self.assertTrue(self.run_hook(self.payload("- 10:35 x\n", str(early))))
        self.assertFalse(self.run_hook(self.payload("- 10:35 x\n", str(late))))

    def test_12_subagent_reads_its_own_transcript(self):
        clock = [call("2026-03-04T10:29:30Z", "date -u"), result("2026-03-04T10:29:31Z", "10:29:30 UTC")]
        parent = self.transcript(clock)
        pl = self.payload("- 10:35 x\n", parent, agent_id="abc1")
        self.assertTrue(self.run_hook(pl))
        self.transcript(clock, "session/subagents/agent-abc1.jsonl")
        self.assertFalse(self.run_hook(pl))

    def test_13_time_range_is_two_stamps(self):
        sys.path.insert(0, str(HOOK.parent))
        import stamp_guard
        got = stamp_guard.stamps("09:00-17:00 shift", False)
        self.assertEqual({k: (v[1], v[2]) for k, v in got.items()}, {"09:00": (540, None), "17:00": (1020, None)})
        both = self.transcript([user("2026-03-04T08:00:00Z", "shift 09:00-17:00")], "both.jsonl")
        one = self.transcript([user("2026-03-04T08:00:00Z", "start 09:00")], "one.jsonl")
        self.assertFalse(self.run_hook(self.payload("- shift 09:00-17:00\n", both)))
        self.assertTrue(self.run_hook(self.payload("- shift 09:00-17:00\n", one)))

    def test_14_written_time_with_numeric_offset_counts(self):
        rfc = self.transcript([result("2026-03-04T08:00:00Z", "Tue, 04 Mar 2026 14:05:00 +0200")], "rfc.jsonl")
        none = self.transcript([user("2026-03-04T08:00:00Z", "hello")], "none.jsonl")
        self.assertFalse(self.run_hook(self.payload("- 14:05:00 +0200 x\n", rfc)))
        self.assertTrue(self.run_hook(self.payload("- 14:05:00 +0200 x\n", none)))
        iso = self.transcript([result("2026-03-04T08:00:00Z", "2026-03-04T14:05:00+02:00")], "iso.jsonl")
        self.assertFalse(self.run_hook(self.payload("- 2026-03-04T14:05:00+02:00 x\n", iso)))

    def test_template_command_keeps_the_deny(self):
        groups = json.loads(TEMPLATE.read_text())["hooks"]["PreToolUse"]
        cmd = next(h["command"] for g in groups if g.get("matcher") == "Write|Edit|MultiEdit" for h in g["hooks"])
        tp = self.transcript([user("2026-03-04T10:00:00Z", "hello")])
        clock = self.transcript([call("2026-03-04T10:29:30Z", "date -u"), result("2026-03-04T10:29:31Z", "10:29:30 UTC")], "c.jsonl")
        for tpath, denied in ((tp, True), (clock, False)):
            r = subprocess.run(["bash", "-c", cmd], input=json.dumps(self.payload("- 10:35 x\n", tpath)), text=True,
                               capture_output=True, env={**self.env(), "CLAUDE_PROJECT_DIR": str(ROOT)}, timeout=60)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual("permissionDecision" in r.stdout and "deny" in r.stdout, denied, r.stdout)


if __name__ == "__main__":
    unittest.main()
