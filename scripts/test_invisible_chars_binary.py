#!/usr/bin/env python3
"""invisible_chars.py: font, drawing and git object bytes are not read as text; a script with a stray byte still is. Fictional fixtures."""
import sys
import unittest
import zlib
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / ".claude/skills/deep-code-review/scripts"))
import invisible_chars as IC  # noqa: E402

JUNK = b"\x07 \xe2\x80\xae \xff\n"  # BEL, U+202E and one byte that is not UTF-8
OBJ = "testdata/acme.git/objects/ab/" + "0" * 38


def rules(rel, raw):
    return sorted(r for _, r, _ in IC.scan_file(rel, raw))


class Binary(unittest.TestCase):
    def test_binary_files_give_nothing(self):
        for rel, raw in (("font/0-255.pbf", "\x07 glyph \u202e".encode()), ("art/logo.ai", b"%PDF-1.5\n" + JUNK), (OBJ, b"x\x01" + JUNK)):
            self.assertEqual(rules(rel, raw), [], rel)
        obj = zlib.compress(b"blob 6\0hello\n" * 40)
        self.assertEqual(rules(OBJ, obj), [])

    def test_look_alikes_still_report(self):
        both = ["control-char", "hidden-unicode"]
        for rel, raw in (("bin/deploy", b"#!/bin/sh\n# caf\xe9\n" + JUNK), ("bin/x", b"x" + JUNK), ("art/notes.ai", JUNK),
                         (OBJ, b"#!/bin/sh\n" + JUNK), (OBJ, "x\x07 \u202e\n".encode()), ("objects/ab/short", b"x" + JUNK)):
            self.assertEqual(rules(rel, raw), both, (rel, raw))


if __name__ == "__main__":
    unittest.main()
