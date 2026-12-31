#!/usr/bin/env python3
"""token_report.py: a lane whose start was already in the cache read it, so the startup shares stay within what the lanes paid.

Made-up lane of three turns with a start of 45K tokens, which each turn holds. At a read price of 0.025 it paid 45,000 x 1.25 + 2 x 1,125 = 58,500 when the
first turn wrote the start, and 5,000 x 1.25 + 40,000 x 0.025 + 2 x 1,125 = 9,500 when an earlier lane had left 40K of it in the cache.
"""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / ".claude/skills/agentic-ceo/scripts"))
import token_report as tr  # noqa: E402


def turn(rid, second, read, write):
    return json.dumps({"type": "assistant", "requestId": rid, "timestamp": f"2026-01-01T00:00:{second:02d}+00:00", "message": {
        "model": "claude-fable-5-2", "usage": {"input_tokens": 0, "output_tokens": 1, "cache_read_input_tokens": read,
                                               "cache_creation": {"ephemeral_5m_input_tokens": write}}}}) + "\n"


class WarmStart(unittest.TestCase):
    def shares(self, cached, file_bytes=0, again=0):
        """(CLAUDE.md, the rest of the start) as shares of what the lane paid. `again` = tokens that its second turn wrote once more, after a pause."""
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": tmp}):
            root = Path(tmp)
            (root / "s" / "subagents").mkdir(parents=True)
            (root / "proj").mkdir()
            if file_bytes:
                (root / "proj" / "CLAUDE.md").write_text("x" * file_bytes)
            (root / "s.jsonl").write_text(turn("m", 0, 0, 1000))
            (root / "s" / "subagents" / "agent-1.jsonl").write_text(turn("a", 1, cached, 45_000 - cached) + turn("b", 2, 45_000 - again, again) + turn("c", 3, 45_000, 0))
            r = tr.build_report(str(root / "s.jsonl"), None, 5, tr.DEFAULT_RATES, project=str(root / "proj"))
            [lane] = r["all_subagents"]
            files = tr.startup_files(str(root / "proj"), [lane], lane["own_ie"])
        return [f["share_of_session_ie"] for f in files], r["startup_remainder"]["share_of_lane_ie"]

    def test_a_lane_that_holds_only_its_start_paid_exactly_that(self):
        self.assertEqual([self.shares(0), self.shares(40_000)], [([], 1.0), ([], 1.0)])

    def test_a_file_counts_as_written_as_far_as_the_first_turn_wrote(self):
        # 3,000 tokens fit in the 5,000 written: 3,750 + 2 x 75. 20,000 do not: 5,000 written, 15,000 read, then 2 x 500
        for file_bytes, cost in ((12_000, 3750 + 150), (80_000, 6250 + 375 + 1000)):
            [file], rest = self.shares(40_000, file_bytes)
            self.assertEqual((file, rest), (round(cost / 9500, 4), round((9500 - cost) / 9500, 4)))

    def test_a_file_larger_than_the_start_costs_no_more_than_the_lane_paid(self):
        self.assertEqual(self.shares(0, 400_000), ([1.0], 0.0))

    def test_file_and_rest_add_up_to_the_start(self):
        for cached in (0, 40_000, 45_000):
            [file], rest = self.shares(cached, 12_000)
            self.assertAlmostEqual(file + rest, 1.0, places=3)

    def test_a_start_that_a_pause_made_the_lane_write_again_counts_as_written_twice(self):
        # the lane holds nothing but its start, so 3,000 of the 45,000 tokens cost 3,000 / 45,000 of what it paid
        [file], rest = self.shares(0, 12_000, again=45_000)
        self.assertEqual((file, rest), (round(3 / 45, 4), round(42 / 45, 4)))


if __name__ == "__main__":
    unittest.main()
