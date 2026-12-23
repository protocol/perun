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

    def test_default_handoff_is_readable_not_byte_for_byte(self):
        head = DOC.read_text().split("Compose (opt-in):")[0]
        self.assertNotIn("byte-for-byte", head)
        for want in ("N findings", "numbered line per finding", "`path:line`", "relative to the repo root", "found nothing", "\"important\" → 🔴 Important", "\"nit\" → 🟡 Nit", "any other value → that value"):
            self.assertIn(want, head)


if __name__ == "__main__":
    unittest.main()
