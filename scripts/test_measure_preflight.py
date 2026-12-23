"""Tests for measure_preflight.py on temp fixtures."""
import contextlib, importlib.util, io, json, os, tempfile, unittest
P = os.path.join(os.path.dirname(__file__), "..", ".claude/skills/deep-code-review/scripts/measure_preflight.py")
spec = importlib.util.spec_from_file_location("mp", P)
mp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mp)


def fx(committed, installed, raw=False):
    d = tempfile.mkdtemp()
    os.makedirs(os.path.join(d, "node_modules"))
    for path, v in (("package-lock.json", committed), ("node_modules/.package-lock.json", installed)):
        if v is not None:
            json.dump(v if raw else {"packages": v}, open(os.path.join(d, path), "w"))
    return d


def run(*a):
    b = io.StringIO()
    with contextlib.redirect_stdout(b):
        rc = mp.main(list(a))
    return rc, b.getvalue()


A = {"node_modules/a": {"version": "1.0.0", "integrity": "x"}}
SCOPE = "scope-limit: measured without a passing preflight"


class T(unittest.TestCase):
    def test_match_passes(self):
        rc, out = run("--root", fx(A, A))
        self.assertEqual(rc, 0)
        self.assertNotIn(SCOPE, out)

    def test_version_drift_fails_with_scope_line(self):
        rc, out = run("--root", fx(A, {"node_modules/a": {"version": "0.9.0", "integrity": "x"}}))
        self.assertEqual(rc, 1)
        self.assertIn(SCOPE, out)

    def test_integrity_only_drift_fails(self):
        self.assertEqual(run("--root", fx(A, {"node_modules/a": {"version": "1.0.0", "integrity": "y"}}))[0], 1)

    def test_missing_installed_fails_but_optional_peer_ok(self):
        self.assertEqual(run("--root", fx(A, {}))[0], 1)
        for flag in ("optional", "devOptional", "peer"):
            self.assertEqual(run("--root", fx({"node_modules/o": {"version": "1", flag: True}}, {}))[0], 0, flag)

    def test_installed_not_committed_fails(self):
        self.assertEqual(run("--root", fx({}, A))[0], 1)

    def test_link_and_non_node_modules_keys_skipped(self):
        c = {"node_modules/l": {"link": True, "resolved": "x"}, "packages/app": {"version": "9"}}
        self.assertEqual(run("--root", fx(c, {}))[0], 0)

    def test_dev_types_dir_fails(self):
        d = fx(A, A)
        os.makedirs(os.path.join(d, ".next", "types"))
        self.assertEqual(run("--root", d, "--dev-types", ".next/types")[0], 1)
        self.assertEqual(run("--root", d, "--dev-types", "gone")[0], 0)

    def test_one_lockfile_missing_fails(self):
        self.assertEqual(run("--root", fx(A, None))[0], 1)
        self.assertEqual(run("--root", tempfile.mkdtemp())[0], 1)

    def test_no_packages_key_fails_closed(self):
        self.assertEqual(run("--root", fx({"lockfileVersion": 1}, A, raw=True))[0], 1)


if __name__ == "__main__":
    unittest.main()
