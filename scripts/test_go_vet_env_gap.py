#!/usr/bin/env python3
"""audit_sweep.py counts a go vet run that could not load a package as a gap of the environment, as the other Go tools' gaps."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / ".claude/skills/deep-code-review/scripts"))
import audit_sweep


class GoVetGap(unittest.TestCase):
    def test_unloaded_package(self):
        row = {"tool": "go-vet", "rule": "not-checked", "file": "", "message": "a package could not be loaded, so nothing was checked"}
        self.assertTrue(audit_sweep.env_gap(row))
        self.assertFalse(audit_sweep.env_gap(dict(row, message="unparseable output")))


if __name__ == "__main__":
    unittest.main()
