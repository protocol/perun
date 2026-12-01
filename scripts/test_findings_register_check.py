#!/usr/bin/env python3
"""Tests: findings_register_check.py. Red cases from the issue's Test line: a due date that is not first_detected plus the
severity window is flagged; two rows with one fingerprint are flagged with the fold target (earliest detection, its severity);
a clean register exits 0; bad input exits 2; --window overrides the example windows. Fictional data only."""
import os
import subprocess
import sys
import tempfile
import unittest

S = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".claude", "skills", "deep-code-review", "scripts", "findings_register_check.py")
HEAD = "id\tseverity\tfirst_detected\tdue\tfingerprint\n"


def run(body, *args, head=HEAD, raw=None, as_dir=False):
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, "r.tsv")
        if as_dir:
            os.mkdir(p)
        else:
            with open(p, "wb") as f:
                f.write(raw if raw is not None else (head + body).encode())
        r = subprocess.run([sys.executable, "-I", S, p, *args], capture_output=True, text=True)
    return r.returncode, r.stdout, r.stderr


class T(unittest.TestCase):
    def test_clean(self):
        self.assertEqual(run("F1\tHigh\t2026-01-01\t2026-01-31\ta1\nF2\tcritical\t2026-01-01\t2026-01-08\tb2\nF3\tlow\t2026-01-01\t2026-04-01\t\nF4\tmedium\t2026-01-01\t2026-03-02\t\n")[:2], (0, ""))

    def test_due_mismatch(self):
        rc, out, _ = run("F1\thigh\t2026-01-01\t2026-02-05\ta1\n")
        self.assertEqual(rc, 1)
        self.assertIn("due-mismatch\tF1", out)
        self.assertIn("expected 2026-01-31", out)

    def test_duplicate_fold_keeps_earliest_and_its_severity(self):
        rc, out, _ = run("F9\tmedium\t2026-03-01\t2026-04-30\tsame\nF1\thigh\t2026-01-01\t2026-01-31\tsame\n")
        self.assertEqual(rc, 1)
        self.assertEqual(out.count("duplicate"), 1)
        self.assertIn("fold into F1 (first detected 2026-01-01, severity high)", out)
        self.assertIn("also in F9", out)

    def test_blank_fingerprints_are_not_duplicates(self):
        self.assertEqual(run("F1\tlow\t2026-01-01\t2026-04-01\t\nF2\tlow\t2026-01-01\t2026-04-01\t\n")[0], 0)

    def test_unknown_severity_flagged(self):
        rc, out, _ = run("F1\tsevere\t2026-01-01\t2026-01-31\ta\n")
        self.assertEqual((rc, "no-window\tF1" in out), (1, True))

    def test_window_flag_overrides(self):
        self.assertEqual(run("F1\thigh\t2026-01-01\t2026-01-15\ta\n", "--window", "high=14")[0], 0)
        self.assertEqual(run("F1\thigh\t2026-01-01\t2026-01-31\ta\n", "--window", "high=14")[0], 1)

    def test_bad_input_exits_2(self):
        self.assertEqual(run("F1\thigh\tsoon\t2026-01-31\ta\n")[0], 2)
        self.assertEqual(run("F1\thigh\n", head="id\tseverity\n")[0], 2)
        self.assertEqual(run("", "--window", "high")[0], 2)
        r = subprocess.run([sys.executable, "-I", S, "/nonexistent/none.tsv"], capture_output=True, text=True)
        self.assertEqual(r.returncode, 2)

    def assert_bad(self, *a, **k):
        rc, out, _ = run(*a, **k)
        self.assertEqual((rc, out), (2, ""))

    def test_short_row(self):
        self.assert_bad("F1\thigh\n")

    def test_empty_file(self):
        self.assert_bad("", raw=b"")

    def test_bad_due_date(self):
        self.assert_bad("F1\thigh\t2026-01-01\tsoon\ta\n")

    def test_directory_path(self):
        self.assert_bad("", as_dir=True)

    def test_non_utf8(self):
        self.assert_bad("", raw=b"id\tseverity\tfirst_detected\tdue\tfingerprint\nF\xff\n")

    def test_bad_window_values(self):
        row = "F1\thigh\t2026-01-01\t2026-01-31\ta\n"
        for w in ("high=x", "high=\u00b2", "high=", "high=-1", "high=3651", "high=1,HIGH=2"):
            with self.subTest(w=w):
                self.assert_bad(row, "--window", w)

    def test_empty_window_value(self):
        self.assert_bad("", "--window", "")

    def test_header_only_is_clean(self):
        self.assertEqual(run("")[:2], (0, ""))

    def test_bom_header(self):
        self.assertEqual(run("", raw=b"\xef\xbb\xbf" + HEAD.encode())[0], 0)


if __name__ == "__main__":
    unittest.main()
