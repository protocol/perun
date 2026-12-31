#!/usr/bin/env python3
"""The Scope section of the lane preamble has a place for the plan's non-goals, on the line about asks outside the brief."""
import unittest
from pathlib import Path

PREAMBLE = Path(__file__).resolve().parent.parent / ".claude/skills/agentic-delivery/templates/lane-preamble.md"


class NonGoals(unittest.TestCase):
    def test_scope_line(self):
        line = [x for x in PREAMBLE.read_text().splitlines() if x.startswith("- Any ask outside this brief's scope:")]
        self.assertEqual(len(line), 1)
        self.assertTrue(line[0].endswith("Non-goals from the plan: `<list>`."), line[0])


if __name__ == "__main__":
    unittest.main()
