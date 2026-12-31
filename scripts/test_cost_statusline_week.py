#!/usr/bin/env python3
"""Tests for the weekly part of cost_statusline.py: `week <pct>` and, when the average pace since the window began
would fill the week before its reset, `, full <weekday HH:MM>` in local time. All values are made up.
"""
import os
import sys
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / ".claude/skills/agentic-delivery/scripts"))
import cost_statusline as cs  # noqa: E402

NOW = datetime(2026, 1, 5, 12, 0, tzinfo=timezone.utc)  # a Monday


class Week(unittest.TestCase):
    def setUp(self):
        self.tz("UTC")

    def tz(self, name):
        patch = mock.patch.dict(os.environ, {"TZ": name})
        patch.start()
        self.addCleanup(time.tzset)  # cleanups run last-first: the old TZ is back before this re-reads it
        self.addCleanup(patch.stop)
        time.tzset()

    def line(self, pct, elapsed=timedelta(days=3), now=NOW, **week):
        week = {"used_percentage": pct, "resets_at": (now - elapsed + timedelta(days=7)).timestamp(), **week}
        return cs.render({"rate_limits": {"seven_day": week}}, now=now)

    def test_pace_lasts_until_reset(self):
        self.assertEqual(self.line(40), "week 40%")  # 3 of 7 days gone allows 42.9%

    def test_pace_runs_out_before_reset(self):
        self.assertEqual(self.line(66), "week 66%, full Wed 01:05")  # 72h * 34 / 66 = 37h05m after Mon 12:00

    def test_at_or_above_limit(self):
        self.assertEqual(self.line(100), "week 100%")
        self.assertEqual(self.line(130), "week 100%")

    def test_just_below_limit_is_not_shown_as_full(self):
        self.assertEqual(self.line(99.7), "week 99%, full Mon 12:12")

    def test_zero_percent(self):
        self.assertEqual(self.line(0), "week 0%")

    def test_first_six_hours_show_percentage_alone(self):
        self.assertEqual(self.line(50, timedelta(hours=5, minutes=59)), "week 50%")
        self.assertEqual(self.line(50, timedelta(hours=6)), "week 50%, full Mon 18:00")

    def test_window_across_a_clock_change(self):
        self.tz("Europe/Warsaw")  # clocks go back on 25 October 2026
        now = datetime(2026, 10, 24, 12, 0, tzinfo=timezone.utc)
        # 48h used 60%, so full 32h later: Sun 20:00 UTC, which is 21:00 local after the change
        self.assertEqual(self.line(60, timedelta(days=2), now), "week 60%, full Sun 21:00")

    def test_bad_or_missing_figures_show_nothing(self):
        for bad in (None, "66", True, -1, float("nan"), float("inf"), [], {}):
            self.assertEqual(self.line(bad), "", bad)
            self.assertEqual(self.line(66, resets_at=bad), "", bad)
        for reset in (NOW.timestamp(), NOW.timestamp() - 1, NOW.timestamp() + 7 * 86400 + 1, 10 ** 400):
            self.assertEqual(self.line(66, resets_at=reset), "", reset)
        for limits in ("x", [], {"seven_day": "x"}, {"seven_day": {"used_percentage": 66}},
                       {"seven_day": {"resets_at": NOW.timestamp() + 3600}}):
            self.assertEqual(cs.render({"rate_limits": limits}, now=NOW), "", limits)

    def test_bad_week_keeps_the_rest_of_the_line(self):
        data = {"cost": {"total_cost_usd": 1}, "rate_limits": {"seven_day": {"used_percentage": "x", "resets_at": "y"}}}
        self.assertEqual(cs.render(data, now=NOW), "est $1.00")


if __name__ == "__main__":
    unittest.main()
