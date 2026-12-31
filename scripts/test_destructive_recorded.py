#!/usr/bin/env python3
"""Tests: the command guard keeps its answer to the recorded command texts in scripts/fixtures/destructive-guard-answers.tsv (answer, tab, text as a JSON string).

The texts are only read, never run. A recorded `allow` can be a known gap, not a wish: when a change of the guard moves an
answer on purpose, change that line in the same commit, so that a reader sees which commands are newly refused or let through.
"""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT / ".claude/skills/agentic-delivery/scripts"))
import destructive_guard as dg  # noqa: E402


class RecordedAnswers(unittest.TestCase):
    def test_every_recorded_text_keeps_its_answer(self):
        lines = (ROOT / "scripts/fixtures/destructive-guard-answers.tsv").read_text(encoding="utf-8").splitlines()
        self.assertGreater(len(lines), 380)
        moved = []
        for want, text in (x.split("\t", 1) for x in lines):
            now = "refuse" if dg.check(json.loads(text)) else "allow"
            if now != want:
                moved.append(f"{want} -> {now}: {text}")
        self.assertEqual(moved, [])


if __name__ == "__main__":
    unittest.main()
