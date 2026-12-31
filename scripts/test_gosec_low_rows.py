#!/usr/bin/env python3
"""gosec's low-value rules in a whole-project scan: hidden and counted, shown with --hygiene and in a change review; a HIGH guess is medium.

Runs the parser part of review_checks.sh alone on a made-up report. Run: python3 scripts/test_gosec_low_rows.py"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / ".claude/skills/deep-code-review/scripts"
PARSER = (SCRIPTS / "review_checks.sh").read_text(encoding="utf-8").split("\nsjson() {\n", 1)[1].split("<<'PY'\n", 1)[1].split("\nPY\n", 1)[0]
RULES = {"G104": ("LOW", "HIGH"), "G301": ("MEDIUM", "HIGH"), "G306": ("MEDIUM", "HIGH"), "G101": ("HIGH", "LOW"), "G404": ("HIGH", "MEDIUM")}


def rows(full, hygiene, key=""):
    """({rule: message}, number of hidden rows) of the made-up report."""
    with tempfile.TemporaryDirectory() as d:
        issues = [{"rule_id": r, "severity": s, "confidence": c, "file": f"{d}/a.go", "line": "7", "details": "d", "cwe": {"id": "1"}} for r, (s, c) in RULES.items()]
        Path(d, "r.json").write_text(json.dumps({"Issues": issues, "Stats": {"files": 1}}))
        env = {**os.environ, "HERE": str(SCRIPTS), "HYG_COUNT": f"{d}/hyg", "REVIEW_FILES": f"{d}/none", "REVIEW_IS_FULL": full, "REVIEW_HYGIENE_SHOW": hygiene, "REVIEW_ROW_KEY": key}
        out = subprocess.run([sys.executable, "-I", "-", "gosec", f"{d}/r.json"], input=PARSER, cwd=d, env=env, capture_output=True, text=True, check=True).stdout
        return {x.split("\t")[2]: x.split("\t")[3] for x in out.splitlines()}, int(Path(d, "hyg").read_text()) if Path(d, "hyg").exists() else 0


class GosecLowRows(unittest.TestCase):
    def test_a_whole_project_scan_hides_and_counts_two_rules(self):
        shown, hidden = rows("1", "0")
        self.assertEqual((sorted(shown), hidden), (["G101", "G306", "G404"], 2))

    def test_hygiene_and_a_change_review_show_every_rule(self):
        for full, hygiene in (("1", "1"), ("0", "0")):
            shown, hidden = rows(full, hygiene)
            self.assertEqual((sorted(shown), hidden), (sorted(RULES), 0))

    def test_a_high_row_that_gosec_itself_doubts_is_medium(self):
        shown, _ = rows("1", "0")
        self.assertIn(", medium]", shown["G101"])
        self.assertIn(", high]", shown["G404"])

    def test_the_repeat_audit_keeps_the_text_it_knows(self):
        shown, _ = rows("1", "0", key="1")
        self.assertIn(", high]", shown["G101"])


if __name__ == "__main__":
    unittest.main()
