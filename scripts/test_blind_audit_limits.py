#!/usr/bin/env python3
"""The public pages that quote the blind audit result (H16) say which version ran and what its task text switched off."""
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class BlindAuditLimits(unittest.TestCase):
    def test_each_page_states_the_limit(self):
        for path, start, words in (
            ("README.md", "- **Whole-repository audit", ("Perun 1.697.0", "no other scanners, git or network")),
            ("docs/scoreboard.md", "| Whole-repository security audit", ("Perun 1.697.0", "switched off other scanners, git and the network")),
            ("docs/perun-vs-rivals.md", "Limits: one run per case, one judge", ("Perun 1.697.0", "so it does not measure a normal audit.")),
        ):
            text = (ROOT / path).read_text(encoding="utf-8")
            line = next(x for x in text.splitlines() if x.startswith(start))
            for word in words:
                self.assertIn(word, line, path)


if __name__ == "__main__":
    unittest.main()
