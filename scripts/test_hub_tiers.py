#!/usr/bin/env python3
"""Tool hub agreement tiers (#2460): two independent engines on the same file, within 3 lines, with the same CWE make rows
"corroborated" and listed first. bandit and ruff-security are one engine. No row is added or removed. Stand-in scanners; no network."""
import json
import os
import unittest

from test_short_answer import Base

SEMGREP = """#!/bin/sh
echo '{"results": [{"path": "run.py", "start": {"line": 9}, "check_id": "x.cmd", "extra": {"message": "cmd", "severity": "ERROR", "metadata": {"cwe": "CWE-78: x"}}}], "errors": [], "paths": {"scanned": ["run.py"]}}'
"""
BANDIT = """#!/bin/sh
echo '{"results": [{"filename": "run.py", "line_number": 1, "test_id": "B307", "issue_cwe": {"id": 95}},
 {"filename": "run.py", "line_number": 11, "test_id": "B602", "issue_cwe": {"id": 78}},
 {"filename": "run.py", "line_number": 20, "test_id": "B605", "issue_cwe": {"id": 78}}]}'
"""


class Tiers(Base):
    def test_agreement_within_three_lines_and_same_cwe(self):
        (self.app / "run.py").write_text("a = 1\n" * 25)
        self.stub("semgrep", SEMGREP)
        self.stub("bandit", BANDIT)
        proc = self.run_checks("--full")
        rows = [r for r in json.loads(proc.stdout) if r["rule"] != "not-checked" and r["tool"] in ("semgrep", "bandit")]
        got = {(r["tool"], r["line"]): r.get("tier") for r in rows}
        # line 20 has the same CWE but is 9 lines from semgrep's row: not the same place
        self.assertEqual(got, {("semgrep", 9): "corroborated", ("bandit", 11): "corroborated", ("bandit", 1): None, ("bandit", 20): None}, proc.stderr)
        self.assertEqual(sorted(r["line"] for r in rows[:2]), [9, 11], rows)
        self.assertTrue(all(" [corroborated by: bandit, semgrep]" in r["message"] for r in rows[:2]), rows)

    def test_short_answer_counts_the_corroborated_rows(self):
        (self.app / "run.py").write_text("a = 1\n" * 25)
        self.stub("semgrep", SEMGREP)
        self.stub("bandit", BANDIT)
        out = self.run_checks("--full", "--short").stdout
        self.assertIn("1 x bandit/B602 (1 corroborated):", out)
        self.assertNotIn("bandit/B307 (", out)


if __name__ == "__main__":
    os.environ.setdefault("PYTHONDONTWRITEBYTECODE", "1")
    unittest.main(defaultTest=["Tiers"])
