"""Tests for rate_window_check.py on temp fixtures."""
import contextlib, importlib.util, io, os, tempfile, unittest
P = os.path.join(os.path.dirname(__file__), "..", ".claude/skills/deep-code-review/scripts/rate_window_check.py")
spec = importlib.util.spec_from_file_location("rw", P)
rw = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rw)
H = "Window-start: 2026-01-10T08:00:00Z\n"


def run(text):
    f = tempfile.NamedTemporaryFile("w", suffix=".md", delete=False)
    f.write(text)
    f.close()
    b = io.StringIO()
    with contextlib.redirect_stdout(b):
        rc = rw.main([f.name])
    os.unlink(f.name)
    return rc, b.getvalue()


class T(unittest.TestCase):
    def test_exact_start_passes(self):
        self.assertEqual(run(H + "Rate-score: flaky = 5.0 | read-start: 2026-01-10T08:00Z\n")[0], 0)

    def test_other_start_fails_naming_score(self):
        rc, out = run(H + "Rate-score: flaky = 0.0 | read-start: 2026-01-03T08:00Z\n")
        self.assertEqual(rc, 1)
        self.assertIn("flaky", out)

    def test_date_only_needs_same_date_and_extra_hours(self):
        self.assertEqual(run(H + "Rate-score: f = 1 | read-start: 2026-01-10 | extra-hours: 8\n")[0], 0)
        self.assertEqual(run(H + "Rate-score: f = 1 | read-start: 2026-01-10\n")[0], 1)
        self.assertEqual(run(H + "Rate-score: f = 1 | read-start: 2026-01-09 | extra-hours: 8\n")[0], 1)

    def test_missing_header_or_bad_input_is_2(self):
        self.assertEqual(run("Rate-score: f = 1 | read-start: 2026-01-10\n")[0], 2)
        self.assertEqual(run("Window-start: soon\n")[0], 2)
        self.assertEqual(run(H + "Rate-score: f = 1 | read-start: later\n")[0], 2)
        self.assertEqual(rw.main(["/nonexistent/x.md"]), 2)

    def test_score_without_read_start_fails(self):
        self.assertEqual(run(H + "Rate-score: f = 1\n")[0], 1)


if __name__ == "__main__":
    unittest.main()
