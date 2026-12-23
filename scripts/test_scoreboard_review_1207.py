#!/usr/bin/env python3
"""Tests for the 2026-12-07 /code-review scoreboard row: verdict computed from the published interval, numbers present in bench-results.md."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import scoreboard as sb  # noqa: E402


class Review1207(unittest.TestCase):
    def test_row_is_a_loss_with_cost_ratio(self):
        (r,) = sb.review_1207_rows()
        self.assertEqual(r["v"], "loss")
        self.assertEqual(r["cost"], "0.75x")
        self.assertEqual(r["date"], "2026-12-07")
        self.assertIn("-0.227 [-0.409, -0.045]", r["q"])

    def test_numbers_held_by_bench_results(self):
        sb.verify(sb.review_1207_rows())  # exits non-zero if a cited number is missing

    def test_interval_sentence_present(self):
        sent = "Seen from the Perun side, strict recall against `/code-review` is -0.227 [-0.409, -0.045]."
        self.assertIn(sent, (sb.REPO / sb.BENCH).read_text())

    def test_row_on_page(self):
        self.assertIn("| Claude Code /code-review | loss (outcome): strict recall 0.591 vs 0.818", sb.build())

    def test_blind_audit_row_is_not_a_win(self):
        (r,) = sb.blind_audit_rows()
        self.assertEqual(r["v"], "not a win")  # interval wider than the 0.10 margin: neither a loss nor a tie
        self.assertIn("found 37 of 46 vs 38 of 46", r["q"])
        sb.verify([r])


if __name__ == "__main__":
    unittest.main()
