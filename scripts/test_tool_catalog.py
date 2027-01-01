#!/usr/bin/env python3
"""docs/tool-coverage.md is generated from the hub wiring and goes stale loudly when the wiring changes."""
import re
import unittest

import tool_catalog as C

SH = "x\nhub=(\n  'alpha;verified;batch;\\.a$;route-only;brew install alpha' # note\n)\n"
MD = ("| `alpha` | Alpha files (`x.a`: all). More text | c |\n"
      "| `beta` (`beta.py`) | Beta flaws. Second sentence | c |\n"
      "| `gone` | Not routed: archived | c |\n")


FACTS = "# c\nalpha\t-\tMIT\tnone\t-\nbeta\t-\tMIT\tnot stated\tpip\ndelta\tDelta files\tMIT\tnone\tpip\n"


class Catalog(unittest.TestCase):
    def test_rows_come_from_the_sources(self):
        page = C.render(["alpha", "beta", "delta"], MD, SH, FACTS)
        self.assertIn("| `alpha` | Alpha files (`x.a`: all) | MIT | none | `brew install alpha` |", page)
        self.assertIn("| `beta` | Beta flaws | MIT | not stated | pip |", page)
        self.assertIn("| `delta` | Delta files | MIT | none | pip |", page)
        self.assertNotIn("gone", page)

    def test_missing_or_empty_value_stops_the_build(self):
        for tools, facts in ((["new"], FACTS), (["delta"], FACTS.replace("Delta files", "-"))):
            with self.assertRaisesRegex(SystemExit, tools[0]):
                C.render(tools, MD, SH, facts)

    def test_skipped_tool_is_left_out(self):
        sh = SH.replace("alpha;verified", "alpha;unverified")
        self.assertNotIn("alpha", C.render(["alpha"], MD, sh, FACTS))

    def test_committed_page_has_no_empty_cell(self):
        rows = [ln for ln in (C.ROOT / C.OUT).read_text(encoding="utf-8").splitlines() if ln.startswith("| `")]
        self.assertTrue(rows)
        for ln in rows:
            cells = [c.strip() for c in re.split(r"(?<!\\)\|", ln)[1:-1]]
            self.assertEqual(len(cells), 5, ln)
            self.assertFalse({"", "-"} & set(cells), ln)

    def test_wiring_change_changes_the_page(self):
        tools = ["alpha"]
        page = C.render(tools, MD, SH, FACTS)
        self.assertNotEqual(page, C.render(tools, MD, SH.replace("install alpha", "install alpha2"), FACTS))
        self.assertNotEqual(page, C.render(tools + ["beta"], MD, SH, FACTS))

    def test_committed_page_is_fresh(self):
        self.assertEqual((C.ROOT / C.OUT).read_text(encoding="utf-8"), C.build())

    def test_release_regen_rebuilds_it(self):
        land = (C.ROOT / "scripts/land-release.sh").read_text(encoding="utf-8")
        self.assertIn("python3 scripts/tool_catalog.py", land)


if __name__ == "__main__":
    unittest.main()
