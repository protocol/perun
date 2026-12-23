#!/usr/bin/env python3
"""Tests: conflict_graph.py finds every conflicting pair, batches by vertex cover, merges only pairs sharing a file, and chain-checks batch 1."""
import importlib.util
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

CG = Path(__file__).resolve().parent.parent / ".claude/skills/agentic-delivery/scripts/conflict_graph.py"
spec = importlib.util.spec_from_file_location("conflict_graph", CG)
cg = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cg)
REAL = cg.git
LINES = [f"line{i}\n" for i in range(1, 31)]


def sh(d, *a):
    env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.com", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.com")
    return subprocess.run(["git", "-C", d, "-c", "commit.gpgsign=false", *a], check=True, capture_output=True, text=True, env=env).stdout.strip()


def head(d, name, files):
    """Commit `files` {path: text} on a branch off main; return its sha."""
    sh(d, "checkout", "-q", "-b", name, "main")
    for p, t in files.items():
        (Path(d) / p).parent.mkdir(parents=True, exist_ok=True)
        (Path(d) / p).write_text(t)
    sh(d, "add", "-A")
    sh(d, "commit", "-q", "-m", name)
    return sh(d, "rev-parse", "HEAD")


def edit(n, text):
    return "".join(text if i == n else l for i, l in enumerate(LINES, 1))


class Graph(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = self.tmp.name
        sh(self.d, "init", "-q", "-b", "main")
        (Path(self.d) / "f").write_text("".join(LINES))
        sh(self.d, "add", "f")
        sh(self.d, "commit", "-q", "-m", "base")
        self.cwd = os.getcwd()
        os.chdir(self.d)
        self.calls = []

        def spy(*a):
            self.calls.append(a)
            return REAL(*a)
        cg.git = spy

    def tearDown(self):
        cg.git = REAL
        os.chdir(self.cwd)
        self.tmp.cleanup()

    def pair_merges(self):
        return [c for c in self.calls if "--name-only" in c and "merge-tree" in c]

    def test_graph_finds_edge_a_fixed_order_union_misses(self):
        a = head(self.d, "A", {"f": edit(1, "a1\n")})
        # B conflicts with A (line 1) and with C (line 15)
        b = head(self.d, "B", {"f": edit(15, "b15\n").replace("line1\n", "b1\n", 1)})
        c = head(self.d, "C", {"f": edit(15, "c15\n")})
        # fixed-order union A, B, C: B stops, so B-C is never tried
        sh(self.d, "checkout", "-q", "--detach", "main")
        sh(self.d, "merge", "-q", "--no-edit", a)
        with self.assertRaises(subprocess.CalledProcessError):
            sh(self.d, "merge", "-q", "--no-edit", b)
        sh(self.d, "merge", "--abort")
        found = cg.edges("main", {"A": a, "B": b, "C": c})
        self.assertEqual(sorted(found), [("A", "B"), ("B", "C")])
        self.assertEqual(found[("A", "B")], ["f"])
        self.assertEqual(cg.batches(["A", "B", "C"], set(found)), [["A", "C"], ["B"]])
        self.assertEqual(cg.chain("main", ["A", "C"], {"A": a, "C": c})[0], None)
        self.assertEqual(len(self.pair_merges()), 3)  # A-C shares f and is merged clean
        r = subprocess.run([sys.executable, str(CG), "main"], input=f"A {a}\nB {b}\nC {c}\n", capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("batch 1: A C\nbatch 2: B\nchain ok ", r.stdout)

    def test_pair_without_common_file_never_merged_and_chain_stop_exits_nonzero(self):
        a = head(self.d, "A", {"d": "file\n"})
        b = head(self.d, "B", {"d/x": "x\n"})  # file vs directory: no shared path, still conflicts
        self.assertEqual(cg.edges("main", {"A": a, "B": b}), {})
        self.assertEqual(self.pair_merges(), [])
        r = subprocess.run([sys.executable, str(CG), "main"], input=f"A {a}\nB {b}\n", capture_output=True, text=True)
        self.assertEqual(r.returncode, 1, r.stderr)
        self.assertIn("batch 1: A B", r.stdout)
        self.assertIn("chain stopped at B", r.stdout)

    def test_bad_input_exits_2(self):
        r = subprocess.run([sys.executable, str(CG), "main"], input="A\n", capture_output=True, text=True)
        self.assertEqual(r.returncode, 2)


if __name__ == "__main__":
    unittest.main()
