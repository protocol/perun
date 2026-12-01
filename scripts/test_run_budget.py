#!/usr/bin/env python3
"""Tests for run_budget.py: each kill switch and each cap stops the run; a missing or malformed config stops it;
all-0 and under-cap pass; the stop JSON carries continue=false, stopReason and a deny; the operating-layer wiring and
the install default exist. Fixtures are synthetic transcripts and repos in a temp dir."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HOOK = ROOT / ".claude/skills/agentic-delivery/scripts/run_budget.py"
TEMPLATE = ROOT / ".claude/skills/agentic-delivery/templates/operating-layer.settings.json"
ZERO = {"max_turns": 0, "max_input_equivalent": 0, "max_minutes": 0}


def turn(i, age_min=0, inp=100):
    ts = (datetime.now(timezone.utc) - timedelta(minutes=age_min)).strftime("%Y-%m-%dT%H:%M:%S.000Z")
    return {"type": "assistant", "requestId": f"r{i}", "timestamp": ts,
            "message": {"role": "assistant", "usage": {"input_tokens": inp, "output_tokens": 5}}}


def run(cfg=ZERO, entries=(), stop_file=False, kill=None, raw_cfg=None, transcript=True):
    """Run the hook in a temp repo; return the parsed stdout JSON (None when it printed nothing)."""
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        if raw_cfg is not None or cfg is not None:
            (root / ".perun").mkdir()
            (root / ".perun/run-budget.json").write_text(raw_cfg if raw_cfg is not None else json.dumps(cfg))
        if stop_file:
            (root / ".perun-stop").write_text("")
        payload = {"cwd": str(root)}
        if transcript:
            (root / "t.jsonl").write_text("".join(json.dumps(e) + "\n" for e in entries))
            payload["transcript_path"] = str(root / "t.jsonl")
        env = {k: v for k, v in os.environ.items() if k not in ("PERUN_KILL", "CLAUDE_PROJECT_DIR")}
        if kill is not None:
            env["PERUN_KILL"] = kill
        p = subprocess.run([sys.executable, str(HOOK)], input=json.dumps(payload), capture_output=True, text=True, env=env)
        assert p.returncode == 0, p.stderr
        return json.loads(p.stdout) if p.stdout.strip() else None


class RunBudget(unittest.TestCase):
    def assertStops(self, out, text):
        self.assertIsNotNone(out)
        self.assertIs(out["continue"], False)
        self.assertIn(text, out["stopReason"])
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny")

    def test_all_zero_passes_without_reading_transcript(self):
        self.assertIsNone(run(ZERO, [turn(i) for i in range(50)]))
        self.assertIsNone(run(ZERO, transcript=False))

    def test_stop_file(self):
        self.assertStops(run(ZERO, stop_file=True), ".perun-stop")

    def test_perun_kill(self):
        self.assertStops(run(ZERO, kill="1"), "PERUN_KILL")
        self.assertIsNone(run(ZERO, kill="0"))

    def test_kill_beats_missing_config(self):
        self.assertStops(run(None, kill="1"), "PERUN_KILL")

    def test_turn_cap(self):
        cfg = {**ZERO, "max_turns": 3}
        self.assertIsNone(run(cfg, [turn(i) for i in range(2)]))
        self.assertStops(run(cfg, [turn(i) for i in range(3)]), "max_turns")

    def test_duplicate_blocks_count_once(self):
        self.assertIsNone(run({**ZERO, "max_turns": 2}, [turn(1), turn(1)]))

    def test_token_cap(self):
        cfg = {**ZERO, "max_input_equivalent": 1000}
        self.assertIsNone(run(cfg, [turn(1, inp=900)]))
        self.assertStops(run(cfg, [turn(1, inp=600), turn(2, inp=600)]), "max_input_equivalent")

    def test_minutes_cap(self):
        cfg = {**ZERO, "max_minutes": 30}
        self.assertIsNone(run(cfg, [turn(1, age_min=10)]))
        self.assertStops(run(cfg, [turn(1, age_min=45), turn(2)]), "max_minutes")

    def test_cap_with_no_transcript_yet_passes(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / ".perun").mkdir()
            (Path(d) / ".perun/run-budget.json").write_text(json.dumps({**ZERO, "max_turns": 1}))
            p = subprocess.run([sys.executable, str(HOOK)], capture_output=True, text=True, env={**os.environ, "CLAUDE_PROJECT_DIR": d},
                               input=json.dumps({"transcript_path": str(Path(d) / "none.jsonl")}))
            self.assertEqual((p.returncode, p.stdout), (0, ""))

    def test_cap_without_transcript_path_stops(self):
        self.assertStops(run({**ZERO, "max_turns": 5}, transcript=False), "transcript_path")

    def test_missing_config_stops(self):
        self.assertStops(run(None), "missing")

    def test_malformed_config_stops(self):
        for raw in ("{not json", "[]", '{"max_turns": -1}', '{"max_turns": "5"}', '{"max_minutes": true}'):
            self.assertStops(run(raw_cfg=raw), "malformed")

    def test_nan_and_infinite_caps_are_malformed(self):
        for raw in ('{"max_turns": NaN}', '{"max_minutes": Infinity}'):
            self.assertStops(run(raw_cfg=raw), "malformed")

    def test_deep_nested_config_stops(self):
        self.assertStops(run(raw_cfg="[" * 200000), "RecursionError")

    def test_non_json_stdin_stops(self):
        p = subprocess.run([sys.executable, str(HOOK)], input="not json", capture_output=True, text=True)
        self.assertEqual(p.returncode, 0)
        self.assertStops(json.loads(p.stdout), "JSONDecodeError")

    def test_wired_in_operating_layer_and_installed_default(self):
        hooks = json.loads(TEMPLATE.read_text())["hooks"]["PreToolUse"]
        self.assertTrue(any("run_budget.py" in h["command"] for e in hooks for h in e["hooks"]))
        inst = (ROOT / "install.sh").read_text()
        self.assertIn('{"max_turns": 0, "max_input_equivalent": 0, "max_minutes": 0}', inst)
        self.assertIn("PERUN_KILL", (ROOT / ".claude/skills/deep-code-review/templates/perun-review.yml").read_text())


@unittest.skipUnless(shutil.which("jq") and shutil.which("bash"), "install.sh needs jq and bash")
class InstallKeepsBudget(unittest.TestCase):
    def test_second_install_leaves_edited_config_byte_identical(self):
        with tempfile.TemporaryDirectory() as d:
            target, home = Path(d) / "app", Path(d) / "home"
            (target / ".claude").mkdir(parents=True)
            home.mkdir()
            (target / ".claude/settings.local.json").write_text("{}")
            env = {**os.environ, "DCR_NO_PROBE": "1", "CLAUDE_CONFIG_DIR": str(home)}
            cmd = ["bash", str(ROOT / "install.sh"), "--with-delivery", "--apply-operating-layer", str(target)]
            cfg = target / ".perun/run-budget.json"
            p = subprocess.run(cmd, capture_output=True, text=True, env=env)
            self.assertEqual(p.returncode, 0, p.stderr)
            self.assertEqual(json.loads(cfg.read_text()), ZERO)
            edited = b'{"max_turns": 7,   "max_input_equivalent": 0, "max_minutes": 5}\n'
            cfg.write_bytes(edited)
            p = subprocess.run(cmd, capture_output=True, text=True, env=env)
            self.assertEqual(p.returncode, 0, p.stderr)
            self.assertEqual(cfg.read_bytes(), edited)


if __name__ == "__main__":
    unittest.main()
