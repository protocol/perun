#!/usr/bin/env python3
"""The audit page explains its own numbers: a repository where every check ran but code was left out is "checked partly", and rows that Perun hides are neither counted nor in the JSON file. Made-up result files, no scan."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

DRIVER = Path(__file__).resolve().parent.parent / ".claude/skills/deep-code-review/scripts/org_audit_driver.py"
LEFT = "not checked, so findings may be missing: 2 file(s) left out by folder name; places: dist/"


class LeftOut(unittest.TestCase):
    def test_the_page_says_why_partly_and_that_rows_are_hidden(self):
        with tempfile.TemporaryDirectory() as t:
            Path(t, "acme__web-20261229.json").write_text(json.dumps([{"file": "", "line": 0, "rule": "not-checked", "message": LEFT, "text": "not-checked: " + LEFT, "tool": "review-scope"}]))
            Path(t, "summary-20261229.tsv").write_text(f"repo\tstatus\tfindings\tnot_checked_or_reason\nacme/web\tOK\t0\treview-scope ({LEFT})\n")
            subprocess.run([sys.executable, str(DRIVER), "--page", "--out", t], check=True, capture_output=True)
            page = Path(t, "PAGE-20261229.md").read_text()
        self.assertIn("| `acme/web` | checked partly |", page)
        self.assertIn("did not run, or when code in it was left out (`review-scope`)", page)
        self.assertIn("Rows that Perun hides as low value are in neither", page)


if __name__ == "__main__":
    unittest.main()
