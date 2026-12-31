#!/usr/bin/env python3
"""A failed GitHub answer is never reported as a clean one (tracker_check.py and `landing_watchdog.py check`)."""
import contextlib
import io
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_landing_watchdog as t  # noqa: E402  (fixtures; also puts the delivery scripts on sys.path)
import tracker_check as tc  # noqa: E402


def out_of(fn, *a):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = fn(*a)
    return rc, buf.getvalue()


class Tracker(unittest.TestCase):
    def test_failed_gh_is_not_a_plain_no_findings(self):
        with mock.patch.object(tc, "gh_prs", return_value=None):
            rc, out = out_of(tc.main, [])
        self.assertEqual(rc, 0)
        self.assertIn("tracker_check: no findings in what was checked", out)

    def test_everything_checked_keeps_the_plain_line(self):
        with mock.patch.object(tc, "gh_prs", return_value=[]), mock.patch.object(tc, "linear_issues", return_value=[]), \
                mock.patch.dict(os.environ, {"LINEAR_API_KEY": "x"}):
            rc, out = out_of(tc.main, ["--project", "p1"])
        self.assertEqual((rc, out), (0, "tracker_check: no findings\n"))


class Landing(t.Base):
    def check(self, stalled, gql_fails):
        if not stalled:
            self.commit(minutes_ago=5)
            self.push()
        self.set_prs([{**t.GREEN, "statusCheckRollup": [t.OK, t.stage()]}])
        if not gql_fails:  # without this file the fake gh fails on the second call only
            self.set_stages([])
        old = os.getcwd()
        os.chdir(self.repo)
        self.addCleanup(os.chdir, old)
        return out_of(t.lw.check, ["check"])

    def test_failed_marker_read_is_unknown_not_ok(self):
        rc, out = self.check(stalled=False, gql_fails=True)
        self.assertEqual((rc, out), (2, "landing unknown: train marker not read\n"))

    def test_a_stall_with_a_failed_marker_read_stays_a_stall(self):
        rc, out = self.check(stalled=True, gql_fails=True)
        self.assertEqual(rc, 1)
        self.assertIn("Landing stalled", out)
        self.assertIn("train marker not read", out)

    def test_a_read_marker_list_stays_ok(self):
        rc, out = self.check(stalled=False, gql_fails=False)
        self.assertEqual(rc, 0)
        self.assertIn("landing ok", out)


if __name__ == "__main__":
    unittest.main()
