#!/usr/bin/env python3
"""shot_diff.py lists where two screenshots differ (#1591)."""
import os
import struct
import subprocess
import sys
import tempfile
import unittest
import zlib

SCRIPTS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".claude", "skills", "agentic-delivery", "scripts")
DIFF = os.path.join(SCRIPTS, "shot_diff.py")


def png(path, w, h, boxes=(), channels=3, flt=0):
    """Write a white PNG with black `boxes` (x, y, w, h), every row stored with filter type `flt`."""
    rows = [bytearray(b"\xff" * w * channels) for _ in range(h)]
    for x, y, bw, bh in boxes:
        for r in rows[y:y + bh]:
            r[x * channels:(x + bw) * channels] = (b"\0\0\0" + b"\xff" * (channels - 3)) * bw
    raw, prev = bytearray(), bytes(w * channels)
    for r in rows:
        raw.append(flt)
        for i, v in enumerate(r):
            a, b = r[i - channels] if i >= channels else 0, prev[i]
            c = prev[i - channels] if i >= channels else 0
            p = a + b - c
            paeth = min((a, b, c), key=lambda n: abs(p - n))
            raw.append((v - (0, a, b, (a + b) // 2, paeth)[flt]) % 256)
        prev = bytes(r)

    def chunk(kind, body):
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))

    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, {3: 2, 4: 6}[channels], 0, 0, 0))
                + chunk(b"IDAT", zlib.compress(bytes(raw))) + chunk(b"IEND", b""))


class ShotDiff(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def path(self, name, *args, **kw):
        p = os.path.join(self.tmp.name, name)
        if args:
            png(p, *args, **kw)
        return p

    def run_diff(self, *args):
        p = subprocess.run([sys.executable, DIFF, *args], capture_output=True, text=True)
        return p.returncode, p.stdout

    def test_same_picture_passes_whatever_the_encoding(self):
        box = [(3, 4, 10, 6)]
        for flt in range(5):
            rc, out = self.run_diff(self.path("a.png", 40, 30, box), self.path("b.png", 40, 30, box, channels=4, flt=flt))
            self.assertEqual((rc, out.split()[0]), (0, "MATCH"), (flt, out))
            self.assertIn("tolerance 8", out)

    def test_each_differing_region_is_listed(self):
        rc, out = self.run_diff(self.path("a.png", 100, 60), self.path("b.png", 100, 60, [(2, 3, 4, 5), (70, 40, 10, 10)]))
        self.assertEqual(rc, 1, out)
        self.assertIn("x=2 y=3 4x5", out)
        self.assertIn("x=70 y=40 10x10", out)

    def test_threshold(self):
        a, b = self.path("a.png", 100, 100), self.path("b.png", 100, 100, [(0, 0, 1, 1)])
        rc, out = self.run_diff(a, b, "--max-percent", "0.01")
        self.assertEqual(rc, 0, out)
        self.assertIn("x=0 y=0 1x1", out)  # what remains is still listed
        self.assertEqual(self.run_diff(a, b)[0], 1)

    def test_size_difference_is_a_difference(self):
        rc, out = self.run_diff(self.path("a.png", 10, 10), self.path("b.png", 10, 12))
        self.assertEqual(rc, 1, out)
        self.assertIn("10x10", out)
        self.assertIn("10x12", out)

    def test_unreadable_input_is_never_a_match(self):
        a, bad = self.path("a.png", 10, 10), self.path("bad.png")
        with open(bad, "wb") as f:
            f.write(b"not a png")
        cut = self.path("cut.png")
        with open(a, "rb") as src, open(cut, "wb") as f:
            f.write(src.read()[:45])
        for other in (bad, cut, self.path("absent.png")):
            rc, out = self.run_diff(a, other)
            self.assertEqual(rc, 3, out)
            self.assertIn("COULD_NOT_COMPARE", out)


if __name__ == "__main__":
    unittest.main()
