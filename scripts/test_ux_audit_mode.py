#!/usr/bin/env python3
"""A UX or product audit has its own mode: routed, six lenses, every finding tied to evidence (#1570)."""
import os
import re
import unittest

REFS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".claude", "skills", "deep-code-review", "references")


def read(name):
    with open(os.path.join(REFS, name), encoding="utf-8") as f:
        return f.read()


class UxAuditMode(unittest.TestCase):
    def test_full_map_routes_to_it(self):
        self.assertRegex(read("full-map.md"), r"`ux-audit-mode\.md` \(UX or product audit")

    def test_covers_the_lenses_and_demands_evidence(self):
        text = read("ux-audit-mode.md")
        for lens in ("Heuristics", "Accessibility", "Flows", "Copy", "Instrumentation", "Design system"):
            self.assertIn(f"| {lens} |", text)
        self.assertIn("No evidence, no finding", text)
        self.assertIn("NOT CHECKED", text)
        for ref in re.findall(r"`([a-z0-9-]+\.md)`", text):
            self.assertTrue(os.path.isfile(os.path.join(REFS, ref)), ref)


if __name__ == "__main__":
    unittest.main()
