"""Tests for measure_preflight.py --check-rows (audit rows need a preflight PASS or the scope-limit line)."""
import contextlib, importlib.util, io, os, tempfile, unittest
P = os.path.join(os.path.dirname(__file__), "..", ".claude/skills/deep-code-review/scripts/measure_preflight.py")
spec = importlib.util.spec_from_file_location("mp", P)
mp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mp)
SCOPE = "scope-limit: measured without a passing preflight"


def run(text):
    f = tempfile.NamedTemporaryFile("w", suffix=".md", delete=False)
    f.write(text)
    f.close()
    b = io.StringIO()
    with contextlib.redirect_stdout(b):
        rc = mp.main(["--check-rows", f.name])
    os.unlink(f.name)
    return rc, b.getvalue()


class T(unittest.TestCase):
    def test_pass_and_scope_rows_clean(self):
        self.assertEqual(run(f"measurement: load | preflight: PASS\nmeasurement: size | {SCOPE}\nnotes\n")[0], 0)

    def test_bare_row_fails_naming_it(self):
        rc, out = run(f"measurement: load | preflight: PASS\nmeasurement: build-time | 41s\n")
        self.assertEqual(rc, 1)
        self.assertIn("build-time", out)
        self.assertNotIn("load", out)

    def test_failed_preflight_without_scope_fails(self):
        self.assertEqual(run("measurement: x | preflight: FAIL\n")[0], 1)

    def test_unreadable_is_2(self):
        self.assertEqual(mp.main(["--check-rows", "/nonexistent/rows.md"]), 2)


if __name__ == "__main__":
    unittest.main()
