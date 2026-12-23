"""Tests: report_contract_lint.py accepts the three "In one line" verdicts and still fails "ready to ship"."""
import unittest

from test_report_contract_lint import lint, report

VERDICTS = ("\U0001F7E2 Healthy", "\U0001F7E1 Needs attention", "\U0001F534 Not ready to ship")


class Verdicts(unittest.TestCase):
    def test_three_colours_pass(self):
        for verdict in VERDICTS:
            with self.subTest(verdict):
                self.assertEqual(lint("## In one line\n" + verdict + " \u2014 one plain sentence.\n\n" + report()), (0, "ok\n"))

    def test_unnegated_verdict_still_fails(self):
        rc, out = lint(report(extra="The app is ready to ship.\n"))
        self.assertEqual(rc, 1, out)
        self.assertIn("safety-claim", out)


if __name__ == "__main__":
    unittest.main()
