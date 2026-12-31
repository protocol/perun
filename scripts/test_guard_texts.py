#!/usr/bin/env python3
"""The first lines of shell_text.py and lane_cwd_guard.py: each form with CMD in it is read, or missed, as they say, so they cannot promise more than the
guards do. The examples are only text for the guards; none of them is run."""
import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / ".claude/skills/agentic-delivery/scripts"))
import bypass_guard  # noqa: E402
import lane_cwd_guard  # noqa: E402
import shell_text  # noqa: E402


class Texts(unittest.TestCase):
    def examples(self, text, cmd, judge, want):
        """`judge` gives `want` for each example of `text`, with `cmd` in the place of CMD."""
        found = re.findall(r"`([^`]*CMD[^`]*)`", text)
        self.assertGreater(len(found), 2)
        for form in found:
            with self.subTest(form):
                self.assertEqual(judge(form.replace("CMD", cmd)), want)

    def test_missed_forms_of_the_reader(self):
        self.examples(shell_text.__doc__, "git commit --no-verify -m x", bypass_guard.bypass, "")

    def test_lane_guard(self):
        read, _, missed = lane_cwd_guard.__doc__.partition("Best effort")
        for text, want in ((read, ["/w"]), (missed, [])):
            self.examples(text, "git add -A", lambda c: lane_cwd_guard.bash_targets(c, "/w"), want)
        self.assertEqual(lane_cwd_guard.bash_targets('cd "$D"; git add -A', "/w"), ["/w/$D"])


if __name__ == "__main__":
    unittest.main()
