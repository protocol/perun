#!/usr/bin/env python3
"""Tests for scripts/bench_data.py and scripts/fetch-bench.sh: the skip and required-data lines, and
restoring the raw runs from the tag."""
import contextlib
import io
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import bench_data

FETCH = Path(__file__).resolve().parent / "fetch-bench.sh"


class Need(unittest.TestCase):
    def run_need(self, require):
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, {"REQUIRE_BENCH": require}):
            (Path(d) / "raw.txt").write_text("x")
            self.assertIsNone(bench_data.need("raw.txt", Path(d)))
            out = io.StringIO()
            with contextlib.redirect_stdout(out), self.assertRaises(SystemExit) as e:
                bench_data.need("gone.txt", Path(d))
        self.assertEqual(out.getvalue().count("\n"), 1)
        self.assertIn(f"tag {bench_data.TAG} with: bash scripts/fetch-bench.sh", out.getvalue())
        return e.exception.code, out.getvalue().split(":")[0]

    def test_absent_skips_locally(self):
        self.assertEqual(self.run_need(""), (0, "SKIP"))

    def test_absent_fails_when_required(self):
        self.assertEqual(self.run_need("1"), (1, "FAIL"))


class Fetch(unittest.TestCase):
    def fixture(self, d, record):
        """A repo with docs/bench tagged in full, then cut; `record` patches the script's recorded tree to the fixture's."""
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        r = Path(d)

        def git(*a):
            return subprocess.run(["git", "-C", d, "-c", "user.name=t", "-c", "user.email=t@example.com",
                                   "-c", "commit.gpgsign=false", "-c", "tag.gpgsign=false", *a],
                                  check=True, capture_output=True, text=True, env=env).stdout

        git("init", "-q")
        for rel, text in (("a/README.md", "old"), ("a/outputs/1.txt", "raw"), ("b/outputs/kept.txt", "kept"),
                          ("b/outputs/2.txt", "raw2"), ("b/outputs/[x]*?.txt", "glob")):
            (r / "docs/bench" / rel).parent.mkdir(parents=True, exist_ok=True)
            (r / "docs/bench" / rel).write_text(text + "\n")
        git("add", "-A")
        git("commit", "-qm", "full")
        git("tag", bench_data.TAG)
        git("rm", "-qr", "docs/bench/a/outputs", "docs/bench/b/outputs/2.txt", ":(literal)docs/bench/b/outputs/[x]*?.txt")
        (r / "docs/bench/a/README.md").write_text("new\n")
        (r / "scripts").mkdir()
        script = FETCH.read_text()
        if record:
            tree = git("rev-parse", f"{bench_data.TAG}:docs/bench").strip()
            script = script.replace("cc75de0fc6ac2479907276356064048ba991ec7a", tree)
        (r / "scripts/fetch-bench.sh").write_text(script)
        git("add", "-A")
        git("commit", "-qm", "cut")
        return r, git, lambda: subprocess.run(["bash", str(r / "scripts/fetch-bench.sh")], capture_output=True, text=True, env=env)

    def test_restores_untracked_keeps_existing_and_new_files_stay_visible(self):
        with tempfile.TemporaryDirectory() as d:
            r, git, fetch = self.fixture(d, record=True)
            for _ in range(2):  # a second run changes nothing
                self.assertEqual(fetch().returncode, 0)
            self.assertEqual((r / "docs/bench/a/outputs/1.txt").read_text(), "raw\n")
            self.assertEqual((r / "docs/bench/b/outputs/2.txt").read_text(), "raw2\n")
            self.assertEqual((r / "docs/bench/a/README.md").read_text(), "new\n")
            self.assertEqual(git("status", "--porcelain"), "")
            for rel in ("new.txt", "a/new.txt", "b/outputs/new.txt", "c/new.txt"):
                (r / "docs/bench" / rel).parent.mkdir(parents=True, exist_ok=True)
                (r / "docs/bench" / rel).write_text("x")
            self.assertEqual(sorted(git("status", "--porcelain", "-uall").split("\n")[:-1]),
                             [f"?? docs/bench/{p}" for p in ("a/new.txt", "b/outputs/new.txt", "c/new.txt", "new.txt")])

    def test_interrupted_run_leaves_nothing_untracked_and_exclude_does_not_grow(self):
        with tempfile.TemporaryDirectory() as d:
            r, git, fetch = self.fixture(d, record=True)
            for rel, text in (("a/outputs/1.txt", "raw"), ("b/outputs/2.txt", "raw2"), ("a/new.txt", "mine")):
                (r / "docs/bench" / rel).parent.mkdir(parents=True, exist_ok=True)
                (r / "docs/bench" / rel).write_text(text + "\n")
            self.assertEqual(fetch().returncode, 0)
            self.assertEqual(git("status", "--porcelain", "-uall"), "?? docs/bench/a/new.txt\n")
            exclude = (r / ".git/info/exclude").read_bytes()
            self.assertEqual(fetch().returncode, 0)
            self.assertEqual((r / ".git/info/exclude").read_bytes(), exclude)

    def test_exclude_without_final_newline_keeps_the_last_rule(self):
        with tempfile.TemporaryDirectory() as d:
            r, git, fetch = self.fixture(d, record=True)
            exclude = r / ".git/info/exclude"
            exclude.write_text("mine.log")
            self.assertEqual(fetch().returncode, 0)
            self.assertIn("mine.log", exclude.read_text().splitlines())
            self.assertEqual(git("status", "--porcelain", "-uall"), "")
            first = exclude.read_bytes()
            self.assertEqual(fetch().returncode, 0)
            self.assertEqual(exclude.read_bytes(), first)

    @unittest.skipIf(os.geteuid() == 0, "root can write a read-only file")
    def test_fails_when_exclude_cannot_be_written(self):
        with tempfile.TemporaryDirectory() as d:
            r, _, fetch = self.fixture(d, record=True)
            (r / ".git/info/exclude").chmod(0o444)
            p = fetch()
            self.assertNotEqual(p.returncode, 0)
            self.assertNotIn("restored", p.stdout)

    def test_rerun_names_a_cut_off_file_instead_of_reporting_success(self):
        with tempfile.TemporaryDirectory() as d:
            r, git, fetch = self.fixture(d, record=True)
            self.assertEqual(fetch().returncode, 0)
            cut = r / "docs/bench/a/outputs/1.txt"
            cut.write_text("")  # what a killed checkout leaves behind
            p = fetch()
            self.assertEqual(p.returncode, 1)
            self.assertIn("docs/bench/a/outputs/1.txt", p.stderr)
            self.assertNotIn("restored", p.stdout)
            self.assertEqual(cut.read_text(), "")
            self.assertEqual(git("status", "--porcelain", "-uall"), "")
            cut.unlink()
            self.assertEqual(fetch().returncode, 0)
            self.assertEqual(cut.read_text(), "raw\n")

    def test_stops_when_the_tag_tree_differs_from_the_recorded_one(self):
        with tempfile.TemporaryDirectory() as d:
            r, _, fetch = self.fixture(d, record=False)
            p = fetch()
            self.assertEqual(p.returncode, 1)
            self.assertIn("differs from the recorded tree", p.stderr)
            self.assertFalse((r / "docs/bench/a/outputs").exists())


if __name__ == "__main__":
    unittest.main()
