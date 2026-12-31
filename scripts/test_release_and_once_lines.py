#!/usr/bin/env python3
"""Two review lines stay in the deep-code-review references: where to measure a platform limit, and how to read "once"."""
import unittest
from pathlib import Path

R = Path(__file__).resolve().parent.parent / ".claude/skills/deep-code-review/references"


def flat(name):
    return " ".join((R / name).read_text(encoding="utf-8").split())


class T(unittest.TestCase):
    def test_platform_limit_figures_are_measured_in_the_release_image(self):
        text = flat("release-engineering.md")
        self.assertIn("A figure from another system shows the direction, not the level", text)
        self.assertIn("measure in the release image, with the platform's limits set", text)

    def test_a_once_claim_needs_the_line_that_ensures_it(self):
        self.assertIn('A PR text says "once" or "at start"? Name the line that ensures it, or call it unproven.', flat("method-diff.md"))


if __name__ == "__main__":
    unittest.main()
