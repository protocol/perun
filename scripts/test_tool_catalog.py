#!/usr/bin/env python3
"""docs/tool-coverage.md is generated from the hub wiring and goes stale loudly when the wiring changes."""
import unittest

import tool_catalog as C

SH = "x\nhub=(\n  'alpha;verified;batch;\\.a$;route-only;brew install alpha' # note\n)\n"
MD = ("| `alpha` | Alpha files (`x.a`: all). More text | c |\n"
      "| `beta` (`beta.py`) | Beta flaws. Second sentence | c |\n"
      "| `gone` | Not routed: archived | c |\n")


class Catalog(unittest.TestCase):
    def test_rows_come_from_the_sources(self):
        page = C.render(["alpha", "beta", "delta"], MD, SH)
        self.assertIn("| `alpha` | Alpha files (`x.a`: all) | route-only | `brew install alpha` |", page)
        self.assertIn("| `beta` | Beta flaws | - | - |", page)
        self.assertIn(f"| `delta` | {C.NO_ROW} | - | - |", page)
        self.assertNotIn("gone", page)

    def test_skipped_tool_is_left_out_and_a_stated_license_shown(self):
        sh = SH.replace("alpha;verified", "alpha;unverified")
        self.assertNotIn("alpha", C.render(["alpha"], MD, sh))
        md = MD + "| `epsilon` | Queries | run (license: OSI-licensed code only) | x |\n"
        self.assertIn("| `epsilon` | Queries | OSI-licensed code only | - |", C.render(["epsilon"], md, SH))

    def test_wiring_change_changes_the_page(self):
        tools = ["alpha"]
        self.assertNotEqual(C.render(tools, MD, SH), C.render(tools, MD, SH.replace("install alpha", "install alpha2")))
        self.assertNotEqual(C.render(tools, MD, SH), C.render(tools + ["new"], MD, SH))

    def test_committed_page_is_fresh(self):
        self.assertEqual((C.ROOT / C.OUT).read_text(encoding="utf-8"), C.build())

    def test_release_regen_rebuilds_it(self):
        land = (C.ROOT / "scripts/land-release.sh").read_text(encoding="utf-8")
        self.assertIn("python3 scripts/tool_catalog.py", land)


if __name__ == "__main__":
    unittest.main()
