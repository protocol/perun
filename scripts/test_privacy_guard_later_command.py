#!/usr/bin/env python3
"""privacy_guard: `--subject` counts as a title only for `gh pr merge`, never for a later command after another GitHub write; repeated
global options do not slow the hook down; `gh -R REPO label create` is read. Fictional names, throwaway repository, no network."""
import time
import unittest

from test_privacy_guard import IDENT, Base, P, git


class LaterCommand(Base):
    def setUp(self):
        super().setUp()
        git(self.repo, "remote", "add", "origin", "https://github.com/acme/acme-widgets.git")

    def test_a_later_subject_is_not_the_title_of_an_earlier_write(self):
        self.allowed(f"gh pr comment 5 -b ok && gh pr merge 7 -R acme/acme-gadgets --squash --subject '{IDENT}'")
        self.allowed(f"gh pr create --fill && git send-email --subject '{IDENT}' x.patch")
        self.assertIn("title (pattern 3)", self.denied(f"gh pr comment 5 -b ok && gh pr merge 7 --squash --subject '{IDENT}'"))

    def test_repeated_options_stay_fast(self):
        start = time.process_time()
        for cmd in ("git " + "--git-dir " * 34 + "x; echo tag", "gh --repo" + "=" * 20_000, "gh " + "--repo=x " * 34 + "y"):
            self.assertEqual(P.verdict(cmd, self.repo), (0, ""))
        self.assertLess(time.process_time() - start, 2)  # milliseconds now; 10 s with the ambiguous patterns

    def test_repository_before_label(self):
        self.assertIn("(pattern 3)", self.denied(f"gh -R o/r label create '{IDENT}'"))


if __name__ == "__main__":
    unittest.main()
