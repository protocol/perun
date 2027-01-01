#!/usr/bin/env python3
"""The doctor exits 1 for a stale or broken state and keeps 0 for pure advice. Run: python3 scripts/test_doctor_broken_rows.py"""
import unittest

import perun_doctor


class BrokenRows(unittest.TestCase):
    def test_stale_and_broken_states_count(self):
        for name in ("global copy", "stale local skills", "plugin copy", "hook paths"):
            self.assertTrue(perun_doctor.broken([("WARN", name, "")]), name)

    def test_advice_does_not_count(self):
        for name in ("disk free", "review scanners", "leftover branches", "commit identity"):
            self.assertFalse(perun_doctor.broken([("WARN", name, "")]), name)

    def test_fix_list_is_unchanged(self):
        self.assertEqual(perun_doctor.FIXABLE, {"installed version", "install record", "hook files exist", "hooks wired", "drifted copies"})


if __name__ == "__main__":
    unittest.main()
