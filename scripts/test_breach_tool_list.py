#!/usr/bin/env python3
"""A start over its token budget names the lane type's tool list, so the reader knows what to cut (#2797). Stdlib only."""
import os, sys, tempfile, unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / ".claude/skills/agentic-ceo/scripts"))
import token_report as tr  # noqa: E402


def line(kind, project_files=(), user_files=()):
    """The breach line for a lane of type `kind`; the two lists hold (name, frontmatter body) agent files."""
    with tempfile.TemporaryDirectory() as tmp:
        for base, files in ((Path(tmp, "repo"), project_files), (Path(tmp, "home"), user_files)):
            for name, front in files:
                (base / ".claude/agents").mkdir(parents=True, exist_ok=True)
                (base / ".claude/agents" / f"{name}.md").write_text(f"---\nname: {name}\n{front}---\ntools: body text\n")
        lane = {"file": "a", "label": "a", "tool_calls": 1, "input_equivalent": 1, "startup_tokens": 60000, "agent_type": kind}
        with mock.patch.dict(os.environ, {"HOME": str(Path(tmp, "home"))}):
            [out] = tr.check_budget({"orchestration_share": 0, "all_subagents": [lane]}, tr.DEFAULT_BUDGET, str(Path(tmp, "repo")))
        return out


class BreachToolList(unittest.TestCase):
    def test_general_purpose_has_all_tools(self):
        self.assertTrue(line("general-purpose").endswith("tool list: all tools"))

    def test_a_project_agent_file_is_quoted(self):
        out = line("lane", [("lane", "disallowedTools: mcp__*\n")])
        self.assertTrue(out.endswith("tool list: disallowedTools: mcp__*"), out)
        out = line("lane", [("lane", "tools:\n  - Read\n  - Bash\nmodel: sonnet\n")])
        self.assertTrue(out.endswith("tool list: tools: Read, Bash"), out)

    def test_the_project_file_wins_over_the_user_file(self):
        user = [("lane", "tools: Edit\n")]
        self.assertTrue(line("lane", [("lane", "tools: Read\n")], user).endswith("tools: Read"))
        self.assertTrue(line("lane", user_files=user).endswith("tools: Edit"))
        self.assertTrue(line("lane", [("lane", "model: haiku\n")], user).endswith("tool list: all tools"))

    def test_an_unknown_type_is_not_guessed(self):
        for kind in ("no-such-lane", "../agents/lane", "unknown"):
            self.assertNotIn("tool list", line(kind, [("lane", "tools: Read\n")]))


if __name__ == "__main__":
    unittest.main()
