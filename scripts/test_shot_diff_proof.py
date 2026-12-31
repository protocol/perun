#!/usr/bin/env python3
"""shot_diff.py never accepts a picture that proves nothing, and names a missing reference (#1591)."""
import os
import shutil
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_shot_diff as base

NEW = [(3, 4, 10, 6)]


class Proof(unittest.TestCase):
    setUp, path, run_diff = base.ShotDiff.setUp, base.ShotDiff.path, base.ShotDiff.run_diff

    def refused(self, why, *args):
        rc, out = self.run_diff(*args)
        self.assertEqual((rc, out.split()[0]), (3, "COULD_NOT_COMPARE"), out)
        self.assertIn(why, out)

    def test_shot_that_is_the_reference_file(self):
        ref = self.path("ref.png", 40, 30, NEW)
        link = self.path("link.png")
        os.symlink(ref, link)
        self.refused("reference file itself", ref, ref)
        self.refused("reference file itself", ref, link)

    def test_byte_copy_matches_and_asks_for_the_capture_command(self):
        ref = self.path("ref.png", 40, 30, NEW)
        copy = self.path("copy.png")
        shutil.copy(ref, copy)
        rc, out = self.run_diff(ref, copy)
        self.assertEqual((rc, out.split()[0]), (0, "MATCH"), out)
        self.assertIn("byte for byte the same", out)
        self.assertIn("name the command that took it", out)

    def test_shot_that_is_the_before_picture(self):
        ref = self.path("ref.png", 40, 30, NEW)
        before = self.path("before.png", 40, 30)
        same_bytes = self.path("bytes.png")
        shutil.copy(before, same_bytes)
        same_pixels = self.path("pixels.png", 40, 30, channels=4, flt=2)
        for shot in (before, same_bytes, same_pixels):
            self.refused("same picture as --before", ref, shot, "--before", before)

    def test_different_pictures_stay_silent(self):
        ref = self.path("ref.png", 40, 30, NEW)
        shot = self.path("shot.png", 40, 30, NEW, channels=4)  # same pixels as the reference, own capture
        rc, out = self.run_diff(ref, shot, "--before", self.path("before.png", 40, 30))
        self.assertEqual((rc, out.split()[0]), (0, "MATCH"), out)
        self.assertNotIn("byte for byte", out)

    def test_before_is_described_as_for_visible_changes(self):
        ref = self.path("ref.png", 40, 30, NEW)
        before = self.path("before.png", 40, 30)
        self.assertIn("only for a change that must be visible", self.run_diff(ref, before, "--before", before)[1])
        self.assertIn("only for a change that must be visible", " ".join(self.run_diff("--help")[1].split()))

    def test_unreadable_before_is_never_a_match(self):
        ref, shot = self.path("ref.png", 40, 30, NEW), self.path("shot.png", 40, 30, NEW, channels=4)
        self.refused("absent.png", ref, shot, "--before", self.path("absent.png"))

    def test_missing_reference_says_so_and_where_a_pasted_one_is(self):
        self.refused("no reference file", self.path("pasted.png"), self.path("shot.png", 10, 10))
        out = self.run_diff(self.path("pasted.png"), self.path("shot.png"))[1]
        self.assertIn("images/", out)
        self.assertIn("never report the screen as done", out)


if __name__ == "__main__":
    unittest.main()
