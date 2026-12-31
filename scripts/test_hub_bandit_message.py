#!/usr/bin/env python3
"""A bandit row in the tool hub says what bandit found (its test name), not only where to look. Stand-in scanner; no network."""
import json
import os
import sys
import unittest

from test_short_answer import Base

BANDIT = """#!/bin/sh
echo '{"results": [{"filename": "run.py", "line_number": 1, "test_id": "B104", "test_name": "hardcoded_bind_all_interfaces", "issue_cwe": {"id": 605}}]}'
"""
SEMGREP = """#!/bin/sh
echo '{"results": [{"path": "run.py", "start": {"line": 1}, "check_id": "x.bind", "extra": {"message": "bind", "severity": "WARNING", "metadata": {"cwe": "CWE-605: x"}}}], "errors": [], "paths": {"scanned": ["run.py"]}}'
"""


class BanditMessage(Base):
    def test_row_names_what_was_found(self):
        (self.app / "run.py").write_text("a = 1\n")
        self.stub("bandit", BANDIT)
        proc = self.run_checks("--full")
        messages = [r["message"] for r in json.loads(proc.stdout) if r["tool"] == "bandit"]
        self.assertEqual(len(messages), 1, proc.stderr)
        self.assertTrue(messages[0].startswith("hardcoded_bind_all_interfaces"), messages)

    def test_merging_two_scanners_prints_no_python_warning(self):
        (self.app / "run.py").write_text("a = 1\n")
        self.stub("python3", f'#!/bin/sh\nexec "{sys.executable}" "$@"\n')  # the warning needs Python 3.13 or newer
        self.stub("bandit", BANDIT.replace('"line_number": 1,', '"line_number": 1, "issue_severity": "HIGH",'))
        self.stub("semgrep", SEMGREP)
        proc = self.run_checks("--full")
        self.assertIn("also reported by: bandit", proc.stdout, proc.stderr)
        self.assertNotIn("DeprecationWarning", proc.stdout + proc.stderr)


if __name__ == "__main__":
    os.environ.setdefault("PYTHONDONTWRITEBYTECODE", "1")
    unittest.main(defaultTest=["BanditMessage"])
