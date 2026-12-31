#!/usr/bin/env python3
"""The council packet asks for an owner's yes next to the question it answered.

A yes to one limited question was once quoted without its limit and read as approval
for more. Point 5 of the packet that council_round.py writes must ask for both.
"""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / ".claude/skills/idea-critic/scripts/council_round.py"


class PacketQuestion(unittest.TestCase):
    def test_new_packet_asks_for_the_question_and_its_limits(self):
        with tempfile.TemporaryDirectory() as d:
            subprocess.run([sys.executable, str(SCRIPT), "new", "demo", "--root", d], check=True, capture_output=True)
            packet = next(Path(d, ".perun/rounds").glob("*-demo/packet.md")).read_text(encoding="utf-8")
        point5 = packet.split("## 5. ")[1].split("## 6. ")[0]
        self.assertIn("exact question", point5)
        self.assertIn("limits", point5)


if __name__ == "__main__":
    unittest.main()
