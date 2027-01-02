#!/usr/bin/env python3
"""What `install.sh` does with the lane file: fresh install, update over an old or an edited file, review only (#2797). Stdlib only."""
import os, re, subprocess, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OLD = "---\nname: delivery-lane\ndescription: Default delivery lane.\nmodel: sonnet\n---\nFinal message is one line.\n"


class LaneInstall(unittest.TestCase):
    def install(self, before=None, flags=("--with-delivery", "--apply-operating-layer")):
        """The lane file after an install into a made-up project that held `before` (None = no file); None = no file after."""
        with tempfile.TemporaryDirectory() as tmp:
            home, project = Path(tmp, "home"), Path(tmp, "project")
            lane = project / ".claude/agents/delivery-lane.md"
            home.mkdir()
            project.mkdir()
            if before is not None:
                lane.parent.mkdir(parents=True)
                lane.write_text(before)
            subprocess.run(["bash", str(ROOT / "install.sh"), *flags, str(project)], env={**os.environ, "HOME": str(home)},
                           stdin=subprocess.DEVNULL, check=True, capture_output=True)
            return lane.read_text() if lane.is_file() else None

    def test_a_fresh_install_leaves_out_connected_tools_and_says_how_to_allow_one(self):
        head = self.install().split("\n---\n")[0]
        self.assertIn("\ndisallowedTools: mcp__*", head)
        [hint] = re.findall(r"^# To allow one connected service.*$", head, re.M)
        self.assertIn("mcp__SERVER__*", hint)

    def test_an_update_keeps_an_unchanged_old_file_and_an_edited_one(self):
        for before in (OLD, OLD + "my own line\n"):
            self.assertEqual(self.install(before), before)

    def test_a_review_only_install_writes_no_lane(self):
        self.assertIsNone(self.install(flags=()))


if __name__ == "__main__":
    unittest.main()
