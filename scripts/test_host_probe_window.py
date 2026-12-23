#!/usr/bin/env python3
"""Tests for host_probe.py's opt-in usage-window check (#2227). Synthetic fictional turns; figures hand-computed."""
import os
import sys
import tempfile
import unittest
from unittest import mock
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / ".claude/skills/agentic-delivery/scripts"))
sys.path.insert(0, str(ROOT / ".claude/skills/agentic-ceo/scripts"))
# host_probe reads the host; these tests only use pure functions, so pin the host env.
os.environ.update(PERUN_GATE_CORES="4", PERUN_GATE_LOAD1="0")
import host_probe  # noqa: E402
import token_report as tr  # noqa: E402


def T(hh, mm, inp):
    return {"timestamp": datetime(2026, 10, 2, hh, mm, tzinfo=timezone.utc), "model": "m", "input_tokens": inp,
            "cache_write_5m": 0, "cache_write_1h": 0, "cache_read": 0, "output_tokens": 0}


def six_lanes(now_h, now_m):
    """Window opens 09:00; six lanes, 500 weighted each at open and again at `now`: 6000 spent, 6 open at once."""
    return tr.burn_blocks([], [(f"lane{i}", [T(9, 0, 500), T(now_h, now_m, 500)]) for i in range(6)],
                          now=datetime(2026, 10, 2, now_h, now_m, tzinfo=timezone.utc))


class WindowCheck(unittest.TestCase):
    def test_six_lanes_empty_the_window_in_45_min_holds(self):
        bb = six_lanes(9, 45)  # 6000 in 45 min = 133.3/min; limit 12000 -> 45 min to empty, 255 to the reset
        self.assertEqual(host_probe.window_verdict(bb, 12_000), "HOLD window")
        self.assertEqual(host_probe.window_verdict(bb, 6_000), "HOLD window")  # already spent

    def test_slow_burn_spawns_with_minutes(self):
        # 7 lanes' rate 155.6/min; (100000 - 6000) / 155.6 = 604 min, longer than the 255 left: room for one more lane
        self.assertEqual(host_probe.window_verdict(six_lanes(9, 45), 100_000), "SPAWN window=604min")

    def test_unreadable_usage_cannot_check(self):
        self.assertEqual(host_probe.window_verdict(None, 12_000), "COULD_NOT_CHECK window")
        self.assertEqual(host_probe.read_window(12_000, "/nonexistent/session.jsonl"), None)
        self.assertEqual(host_probe.window_gate("SPAWN", 12_000, "/nonexistent/session.jsonl"), "COULD_NOT_CHECK window")

    def test_no_budget_or_other_verdict_is_unchanged(self):
        self.assertEqual(host_probe.window_gate("SPAWN", None, "/nonexistent/session.jsonl"), "SPAWN")
        self.assertEqual(host_probe.window_gate("HOLD low-ram", 12_000, "/nonexistent/session.jsonl"), "HOLD low-ram")

    def test_window_states_without_a_projection(self):
        self.assertEqual(host_probe.window_verdict(six_lanes(9, 5), 100_000), "SPAWN window=early")  # <15 min in
        ended = tr.burn_blocks([], [("a", [T(9, 0, 500), T(9, 45, 500)])], now=datetime(2026, 10, 2, 15, 0, tzinfo=timezone.utc))
        self.assertEqual(host_probe.window_verdict(ended, 12_000), "SPAWN window=fresh")
        self.assertEqual(host_probe.exit_code("SPAWN window=604min"), 0)
        self.assertEqual(host_probe.exit_code("HOLD window"), 1)

    def test_empty_transcript_cannot_check(self):
        with tempfile.NamedTemporaryFile("w", suffix=".jsonl") as f:  # empty file: no usage blocks
            self.assertEqual(host_probe.window_gate("SPAWN", 12_000, f.name), "COULD_NOT_CHECK window")
        self.assertEqual(host_probe.window_verdict({"blocks": [], "active": None}, 12_000), "COULD_NOT_CHECK window")

    def test_malformed_blocks_cannot_check(self):
        for bad in ({"blocks": [{}], "active": {"weighted": "x", "burn_per_min": 1, "remaining_min": 1}},
                    {"blocks": [{}], "active": {"weighted": 1, "burn_per_min": 1, "remaining_min": 1}}):
            with mock.patch.object(host_probe, "read_window", return_value=bad):
                self.assertEqual(host_probe.window_gate("SPAWN", 12_000), "COULD_NOT_CHECK window")

    def test_bad_window_limit_exits_before_the_canary(self):
        with mock.patch.object(host_probe, "probe", side_effect=AssertionError("canary ran")):
            for lim in ("0", "-5"):
                with self.assertRaises(SystemExit) as cm, mock.patch("sys.stderr"):
                    host_probe.main(["--canary", "true", "--baseline-file", "x", "--window-limit", lim])
                self.assertEqual(cm.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
