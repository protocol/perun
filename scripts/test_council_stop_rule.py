#!/usr/bin/env python3
"""council_round.py close warns, and still exits 0, when point 7 (stop rule) names no command and is not "none"."""
import re
import unittest

import test_council_round as cr
from test_council_round import run


class StopRule(unittest.TestCase):
    setUp, new, fill, record = cr.Round.setUp, cr.Round.new, cr.Round.fill, cr.Round.record

    def closed(self, point7, name):
        folder, _ = self.new(name=name)
        self.fill(folder)
        p = folder / "packet.md"
        p.write_text(re.sub(r"(## 7\..*?-->\n)filled in", lambda m: m[1] + point7, p.read_text(), flags=re.S))
        for seat in folder.glob("*council.md"), folder.glob("twin-*.md"):
            for f in seat:
                f.touch()
        r = run("close", str(folder))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(self.record(folder).is_file())
        return r.stderr

    def test_a_signal_without_a_command_warns_in_one_line(self):
        warned = [x for x in self.closed("Stop when errors rise.", "a").splitlines() if "point 7" in x]
        self.assertEqual(len(warned), 1, warned)
        self.assertIn("command in backticks", warned[0])

    def test_a_command_or_none_stays_silent(self):
        for i, text in enumerate(("Stop when `grep -c ERROR app.log` is above 0.", "None: a one-line text change.",
                                  "```sh\n./check.sh\n```", "Stop when check_errors.py exits 1.")):
            self.assertNotIn("point 7", self.closed(text, f"b{i}"))


if __name__ == "__main__":
    unittest.main()
