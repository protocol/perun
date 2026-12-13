#!/usr/bin/env python3
"""Offline tests for gh_rest.rate_floor: the REST budget guard (mocked subprocess, no network)."""
import json, os, subprocess, sys, unittest
from types import SimpleNamespace as R

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".claude/skills/agentic-delivery/scripts"))
import gh_rest


def fake(stdout="", rc=0, stderr=""):
    return lambda *a, **k: R(returncode=rc, stdout=stdout, stderr=stderr)


def body(left, reset=1800000000):
    return json.dumps({"resources": {"core": {"remaining": left, "reset": reset}, "graphql": {"remaining": 5000}}})


class RateFloor(unittest.TestCase):
    def test_headroom_exits_zero(self):
        self.assertEqual(gh_rest.rate_floor(1000, fake(body(1000))), 0)

    def test_below_floor_exits_one(self):
        self.assertEqual(gh_rest.rate_floor(1000, fake(body(999))), 1)

    def test_floor_is_a_flag_value(self):
        self.assertEqual(gh_rest.rate_floor(10, fake(body(999))), 0)

    def test_zero_prints_reset_and_no_retry(self):
        import contextlib, io
        e = io.StringIO()
        with contextlib.redirect_stderr(e):
            self.assertEqual(gh_rest.rate_floor(1000, fake(body(0))), 1)
        self.assertIn("2027-01-15 08:00:00 UTC", e.getvalue())
        self.assertIn("Do not retry before it", e.getvalue())

    def test_unreadable_exits_two(self):
        self.assertEqual(gh_rest.rate_floor(1000, fake("", 1, "boom")), 2)
        self.assertEqual(gh_rest.rate_floor(1000, fake("{}")), 2)

    def test_run_failure_exits_two(self):
        def boom(*a, **k):
            raise FileNotFoundError("gh")
        self.assertEqual(gh_rest.rate_floor(1000, boom), 2)

    def test_zero_is_limited_even_at_floor_zero(self):
        import contextlib, io
        e = io.StringIO()
        with contextlib.redirect_stderr(e):
            self.assertEqual(gh_rest.rate_floor(0, fake(body(0))), 1)
        self.assertIn("Do not retry before it", e.getvalue())

    def test_non_json_body_exits_two(self):
        self.assertEqual(gh_rest.rate_floor(1000, fake("<html>")), 2)

    def test_cli_default_floor_is_1000(self):
        from unittest import mock
        with mock.patch.object(gh_rest, "rate_floor", return_value=0) as m:
            gh_rest.main(["--rate-floor"])
        m.assert_called_once_with(1000)

    def test_cli_bad_floor(self):
        self.assertEqual(gh_rest.main(["--rate-floor", "x"]), 2)


if __name__ == "__main__":
    unittest.main()
