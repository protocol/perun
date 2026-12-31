#!/usr/bin/env python3
"""Tests: communication-structure's sanity check asks for a total behind "only"/"none", with an eval case."""
import json
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parent.parent / ".claude/skills/communication-structure"


class Total(unittest.TestCase):
    def test_sanity_check_line(self):
        text = (SKILL / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn('Every number, date and name is in the source. "Only"/"none" need a total.', text)

    def test_eval_case(self):
        evals = json.loads((SKILL / "evals/evals.json").read_text(encoding="utf-8"))["evals"]
        case = next(e for e in evals if e["id"] == "only-needs-a-total")
        self.assertIn("9 of 25", case["prompt"])


if __name__ == "__main__":
    unittest.main()
