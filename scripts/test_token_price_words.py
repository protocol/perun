#!/usr/bin/env python3
"""The price that token_report.py names where a user reads a saving: in the "Top levers" line, and in the tip that the Bash lever line points to.

Run: python3 scripts/test_token_price_words.py
"""
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / ".claude/skills/agentic-ceo/scripts"))
import token_report as tr  # noqa: E402

TEXT = tr.render_text(tr.build_report(str(ROOT / "docs/bench/token-levers/session.jsonl"), None))


class PriceWords(unittest.TestCase):
    def test_the_lever_list_says_which_price_it_uses(self):
        line = next(x for x in TEXT.splitlines() if x.startswith("Top levers ("))
        self.assertIn("cache reads count at the model's own price (0.1 where none is known)", line)
        self.assertIn("do not add them", line)

    def test_the_tip_describes_the_same_sum_as_the_lever_line(self):
        source = Path(tr.__file__).read_text(encoding="utf-8")
        price = re.search(r"x turns resent until compaction x ([^,;]+)[,;]", source).group(1)
        self.assertIn(price, (ROOT / "docs/token-cost-tips.md").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
