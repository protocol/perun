#!/usr/bin/env python3
"""The lane that Perun installs starts without connected (MCP) tools, and the doctor names an older lane file that still has them (#2797). Stdlib only."""
import os, re, subprocess, sys, tempfile, unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import perun_doctor as pd  # noqa: E402
import perun_marker  # noqa: E402

LANE = re.search(r"<<'AGENT'\n(.*?)\nAGENT\n", (ROOT / "install.sh").read_text(), re.S)[1]


class LaneTools(unittest.TestCase):
    def row(self, text):
        """The doctor's `lane tools` rows for a project whose lane file holds `text` (None = no file)."""
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"DCR_NO_PROBE": "1"}):
            repo = Path(tmp).resolve()
            if text is not None:
                (repo / ".claude/agents").mkdir(parents=True)
                (repo / ".claude/agents/delivery-lane.md").write_text(text)
            return [(s, d) for s, name, d in pd.check(repo, repo / "elsewhere") if name == "lane tools"]

    def test_the_installed_lane_leaves_out_connected_tools(self):
        self.assertIn("\ndisallowedTools: mcp__*\n", LANE.split("\n---\n")[0] + "\n")
        self.assertEqual(self.row(LANE), [])
        self.assertIn("needs a connected tool you lack", LANE)  # else a lane sent to a Linear issue may guess

    def test_the_conductor_names_the_lane_and_calls_the_batch_size_a_heuristic(self):
        page = (ROOT / ".claude/skills/agentic-ceo/SKILL.md").read_text()
        for words in ("goes to `delivery-lane` if installed", "3-5 related tasks per lane (a starting heuristic)"):  # the eval gates-lane-token-budget expects the second
            self.assertIn(words, page)

    def test_an_older_lane_file_gets_a_hint_that_never_fails(self):
        old = LANE.replace("disallowedTools: mcp__*\n", "")
        [(status, text)] = self.row(old)
        self.assertEqual(status, "INFO")
        self.assertIn("disallowedTools: mcp__*", text)
        self.assertEqual(len(self.row(old + "\ntools: Read is only text here\n")), 1)

    def test_an_edited_lane_file_does_not_stop_updates(self):
        """The doctor and the changelog ask people to edit this file; an update never writes over it."""
        with tempfile.TemporaryDirectory() as tmp:
            lane = Path(tmp, ".claude/agents/delivery-lane.md")
            lane.parent.mkdir(parents=True)
            lane.write_text(LANE)
            for a in (["init", "-q"], ["add", "."], ["-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false", "commit", "-qm", "x"]):
                subprocess.run(["git", *a], cwd=tmp, check=True, capture_output=True)
            marker = perun_marker.record(tmp, [], agent_created=True)
            lane.write_text(LANE.replace("disallowedTools: mcp__*\n", ""))
            self.assertEqual(pd.auto_update().blocker(Path(tmp), marker), "")

    def test_a_chosen_tool_list_or_no_file_gives_no_row(self):
        self.assertEqual(self.row("---\nname: delivery-lane\ntools: Read, Bash\n---\nx\n"), [])
        self.assertEqual(self.row(None), [])

    def test_a_start_over_budget_names_the_lane_type(self):
        """A shorter brief cannot remove tool definitions, so the line says which agent type brought them."""
        sys.path.insert(0, str(ROOT / ".claude/skills/agentic-ceo/scripts"))
        import token_report as tr
        def line(**extra):
            lane = {"file": "a", "label": "a", "tool_calls": 1, "input_equivalent": 1, "startup_tokens": 60000, **extra}
            [out] = tr.check_budget({"orchestration_share": 0, "all_subagents": [lane]}, tr.DEFAULT_BUDGET)
            return out
        self.assertIn("agent type with fewer tools (this lane ran as `general-purpose`)", line(agent_type="general-purpose"))
        self.assertTrue(line(agent_type="unknown").endswith("fewer tools"))


if __name__ == "__main__":
    unittest.main()
