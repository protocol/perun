#!/usr/bin/env python3
"""The spend report's day, week and month rows follow the reader's local calendar (TZ is set inside each test).

Synthetic transcripts (fictional paths, default rates); every turn is one million input tokens unless stated.
"""
import contextlib
import json
import os
import sys
import tempfile
import time
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / ".claude/skills/agentic-ceo/scripts"))
import spend_hub as hub  # noqa: E402
import token_report as tr  # noqa: E402

LA, BERLIN = "America/Los_Angeles", "Europe/Berlin"


@contextlib.contextmanager
def zone(name):
    old = os.environ.get("TZ")
    os.environ["TZ"] = name
    time.tzset()
    try:
        yield
    finally:
        os.environ.pop("TZ") if old is None else os.environ.update(TZ=old)
        time.tzset()


@contextlib.contextmanager
def transcript(*stamps):
    """A projects dir holding one session with one turn per timestamp; turn i has (i + 1) million input tokens."""
    with tempfile.TemporaryDirectory() as d:
        rows = [{"type": "assistant", "requestId": f"r{i}", "timestamp": ts,
                 "message": {"model": "claude-sonnet-5", "usage": {"input_tokens": (i + 1) * 1_000_000}, "content": []}}
                for i, ts in enumerate(stamps)]
        Path(d, "s.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
        yield d


def buckets(tz, by, stamps, since=None):
    with zone(tz), transcript(*stamps) as d:
        roll = tr.build_rollup(d, tr.parse_timestamp(since, local=True) if since else None, by=by)
    rows = [(b["bucket"], b["raw_tokens"] // 1_000_000) for b in roll["buckets"]]
    assert sum(b["raw_tokens"] for b in roll["buckets"]) == sum(s["raw_tokens"] for s in roll["sessions"])
    assert round(sum(b["usd"] for b in roll["buckets"]), 4) == roll["total_usd"]
    return rows


@unittest.skipUnless(hasattr(time, "tzset"), "needs time.tzset")
class LocalDays(unittest.TestCase):
    def test_late_evening_and_after_midnight_land_on_local_days(self):
        for tz, off in ((LA, "-07:00"), (BERLIN, "+01:00")):
            with self.subTest(tz):  # in LA 23:30 is already the next UTC day; in Berlin 00:30 is still the previous one
                self.assertEqual(buckets(tz, "day", (f"2026-03-09T23:30:00{off}", f"2026-03-10T00:30:00{off}")),
                                 [("2026-03-09", 1), ("2026-03-10", 2)])

    def test_first_bucket_is_not_before_the_since_day(self):
        for tz, off in ((LA, "-07:00"), (BERLIN, "+01:00")):
            with self.subTest(tz):
                stamps = (f"2026-03-09T23:30:00{off}", f"2026-03-10T00:30:00{off}", f"2026-03-10T23:30:00{off}")
                self.assertEqual(buckets(tz, "day", stamps, since="2026-03-10"), [("2026-03-10", 5)])

    def test_week_and_month_edges(self):
        stamps = ("2026-05-31T23:30:00-07:00", "2026-06-01T00:30:00-07:00")  # Sunday night, Monday morning; both June in UTC
        self.assertEqual(buckets(LA, "week", stamps), [("2026-05-25", 1), ("2026-06-01", 2)])
        self.assertEqual(buckets(LA, "month", stamps), [("2026-05-01", 1), ("2026-06-01", 2)])

    def test_25_hour_and_23_hour_days(self):
        fall = ("2026-10-31T23:59:59-07:00", "2026-11-01T00:00:00-07:00", "2026-11-01T23:59:59-08:00", "2026-11-02T00:00:00-08:00")
        spring = ("2026-03-07T23:59:59-08:00", "2026-03-08T00:00:00-08:00", "2026-03-08T23:59:59-07:00", "2026-03-09T00:00:00-07:00")
        self.assertEqual(buckets(LA, "day", fall), [("2026-10-31", 1), ("2026-11-01", 5), ("2026-11-02", 4)])
        self.assertEqual(buckets(LA, "day", spring), [("2026-03-07", 1), ("2026-03-08", 5), ("2026-03-09", 4)])

    def test_tz_utc_gives_utc_rows(self):
        stamps = ("2026-03-09T23:30:00-07:00", "2026-03-10T00:30:00+01:00")
        self.assertEqual(buckets("UTC", "day", stamps), [("2026-03-09", 2), ("2026-03-10", 1)])

    def test_a_stamp_with_no_local_date_keeps_the_report(self):
        good = "2026-03-10T12:00:00Z"
        for tz, edge in ((LA, "0001-01-01T00:00:00Z"), (BERLIN, "9999-12-31T23:59:59Z")):  # year 0 and year 10000 in local time
            with self.subTest(tz):
                self.assertEqual(sorted(buckets(tz, "day", (edge, good))), sorted([(edge[:10], 1), ("2026-03-10", 2)]))
                with zone(tz), transcript(edge, good) as d:
                    self.assertEqual(sum(w["turns"] for w in tr.build_outcome(d)["weeks"]), 2)

    def test_outcome_weeks_agree_with_the_since_split(self):
        with zone(LA), transcript("2026-03-08T23:30:00-07:00", "2026-03-09T00:30:00-07:00") as d:
            o = tr.build_outcome(d, tr.parse_timestamp("2026-03-09", local=True))
        self.assertEqual([(w["week"], w["turns"]) for w in o["weeks"]], [("2026-03-02", 1), ("2026-03-09", 1)])
        self.assertEqual((o["before"]["turns"], o["after"]["turns"]), (1, 1))

    def test_hub_default_start_is_local_midnight_across_a_clock_change(self):
        class Now(datetime):
            @classmethod
            def now(cls, tz=None):
                return cls(2026, 3, 12, 12, 0)  # PDT; seven days earlier is still PST
        with zone(LA), tempfile.TemporaryDirectory() as d, mock.patch.object(hub, "datetime", Now), \
                mock.patch.object(hub, "build", return_value={}) as build, mock.patch.object(hub, "render", return_value=""):
            self.assertEqual(hub.main(["--projects", d]), 0)
        self.assertEqual(build.call_args[0][1].isoformat(), "2026-03-05T00:00:00-08:00")


if __name__ == "__main__":
    unittest.main()
