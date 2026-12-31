#!/usr/bin/env python3
"""#2798: the delivery guidance keeps the check and the eval that exercises it."""
import json
import pathlib
import unittest

SKILL = pathlib.Path(__file__).resolve().parents[1] / ".claude/skills/agentic-delivery"


class Guidance(unittest.TestCase):
    def test_reference_states_the_check(self):
        text = (SKILL / "references/fanout-host-sizing.md").read_text(encoding="utf-8")
        for needle in ['what bounds the total expensive work under this one grant', 'releases its last permit']:
            self.assertIn(needle, text)

    def test_eval_exists(self):
        cases = json.loads((SKILL / "evals/evals.json").read_text(encoding="utf-8"))["evals"]
        self.assertIn("nested-pools-share-one-allowance", [c["id"] for c in cases])


if __name__ == "__main__":
    unittest.main()
