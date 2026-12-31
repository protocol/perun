#!/usr/bin/env python3
"""A dropped evil twin reports the call's real stop reason, not a generic line. Stdlib only."""
import unittest

from test_veche_failrecord import OK, council

SEATS = {l: OK for l in ("skeptic", "better-way", "kill-criteria")}


class TwinStopReason(unittest.TestCase):
    def test_failed_twin_call_reports_its_exit_code(self):
        rc, rec, _ = council({**SEATS, "evil-twin": None}, "--twin")
        self.assertEqual(rc, 0)
        self.assertEqual(rec["dropped"][-1], ["evil-twin", "cmd exit 2; raw: (empty); stderr: (empty)"])

    def test_unparseable_twin_keeps_the_parse_reason(self):
        _, rec, _ = council({**SEATS, "evil-twin": '{"verdict": "HOLD"}'}, "--twin")
        self.assertEqual(rec["dropped"][-1], ["evil-twin", 'unparseable or empty dissent; raw: {"verdict": "HOLD"}'])


if __name__ == "__main__":
    unittest.main()
