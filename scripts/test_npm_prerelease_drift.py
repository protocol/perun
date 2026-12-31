#!/usr/bin/env python3
"""Pre-release versions in the npm manifest against lockfile check of dependency_currency.py. No network."""
import importlib.util, os, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("dc", os.path.join(HERE, "..", ".claude/skills/deep-code-review/scripts/dependency_currency.py"))
dc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(dc)


class T(unittest.TestCase):
    """drift_rows on one npm dependency."""

    def rows(self, wanted, locked):
        """Rows for manifest text `wanted` with `locked` as the only locked version."""
        return dc.drift_rows("package.json", [("lib", wanted)], {"lib": [locked]}, "npm")

    def test_in_step(self):
        """The same version, or a release inside a range whose bound carries a pre-release tail."""
        for wanted, locked in (("1.0.0-rc.1", "1.0.0-rc.1"), ("v1.0.0-rc.1", "1.0.0-rc.1"), ("=1.0.0-rc.1", "1.0.0-rc.1"), ("^2.0.0-8", "2.9.1"),
                               ("~1.2.0-beta.1", "1.2.3"), (">=1.0.0-rc.1 <2.0.0-0", "1.5.0"), (">1.0.0-rc.1", "1.0.0"), ("npm:lib@^2.0.0-8", "2.9.1")):
            with self.subTest(wanted=wanted, locked=locked):
                self.assertEqual(self.rows(wanted, locked), [])

    def test_still_reported(self):
        """Another pre-release, the release under an exact pre-release pin, the next major, a lower release."""
        for wanted, locked in (("1.0.0-beta.4", "1.0.0-beta.2"), ("1.0.0-rc.1", "1.0.0"), ("=1.0.0-rc.1", "1.0.1"), ("^1.0.0-beta.4", "1.0.0-beta.2"),
                               ("^1.0.0-beta.4", "2.0.0"), ("^2.3.0-8", "2.2.0"), ("<=1.0.0-rc.1", "1.0.0"), ("<2.0.0-0", "2.0.0")):
            with self.subTest(wanted=wanted, locked=locked):
                self.assertEqual([r["status"] for r in self.rows(wanted, locked)], ["drift"])


if __name__ == "__main__":
    unittest.main()
