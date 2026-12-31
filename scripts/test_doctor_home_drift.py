#!/usr/bin/env python3
"""Tests: the doctor run on the home folder looks for forked copies only in its own hook folders."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import perun_doctor as pd  # noqa: E402


class HomeDrift(unittest.TestCase):
    def drift(self, at_home):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp).resolve()
            for d in ("cache/x", ".claude/hooks", ".claude/perun-rules", "tools"):
                (repo / d).mkdir(parents=True)
                (repo / d / "lane_cap.py").write_text("# changed copy\n")
            with mock.patch.dict(os.environ, {"DCR_NO_PROBE": "1"}):
                rows = pd.check(repo, repo if at_home else repo / "elsewhere")
            return " ".join(detail for _s, name, detail in rows if name == "drifted copies")

    def test_home_looks_only_in_its_hook_folders(self):
        d = self.drift(at_home=True)
        self.assertIn(".claude/hooks/lane_cap.py", d)
        self.assertIn(".claude/perun-rules/lane_cap.py", d)
        self.assertNotIn("cache/x", d)
        self.assertNotIn("tools/", d)

    def test_project_is_walked_whole(self):
        d = self.drift(at_home=False)
        self.assertIn("tools/lane_cap.py", d)
        self.assertIn("cache/x/lane_cap.py", d)


if __name__ == "__main__":
    unittest.main()
