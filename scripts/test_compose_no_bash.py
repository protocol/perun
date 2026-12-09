"""compose.md must keep the user path tool-free: no Bash command, temp file, or compose_check run is asked of the agent."""
import pathlib
import re
import unittest

DOC = pathlib.Path(__file__).resolve().parent.parent / ".claude/skills/deep-code-review/references/compose.md"


class ComposeNoBash(unittest.TestCase):
    def test_no_command_or_temp_file_in_user_path(self):
        text = DOC.read_text()
        for pat in (r"python3?\b", r"<\s*list\b", r"/tmp\b", r"\bheredoc\b", r"cat\s*>", r"\bBash\b", r"\bexits? \d", r"compose_check"):
            self.assertIsNone(re.search(pat, text), f"compose.md asks for a command/temp file: {pat}")

    def test_self_check_remains(self):
        self.assertIn("every CR1..CRN has its own line", DOC.read_text())


if __name__ == "__main__":
    unittest.main()
