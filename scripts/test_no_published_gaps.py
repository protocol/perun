#!/usr/bin/env python3
"""Stop a test or data file from publishing what our own guards still let through.

A list of such inputs is a recipe for getting past a guard, so it stays in private notes until the guard is repaired.
The mark this check reads: a name starting with RESIDUAL or KNOWN_GAP, a `known_gap` key, or a `# Known gaps:`
comment. Rows without one of these marks are not seen.
"""
import ast
import os
import re
import subprocess
import unittest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
MARK = re.compile(r"""^\s*["']?(?:RESIDUAL|KNOWN_GAP)\w*["']?\s*[:=]|["']known[_-]gaps?["']\s*:|^\s*#\s*(?i:known[ _-]gaps?)\s*:""")
# Published before this check existed: {file: (marked lines, rows in RESIDUAL)}. Both may only go down.
ALLOWED = {"scripts/test_flow_alarm.py": (2, 5)}


def marked(lines):
    """Numbers of the lines that carry the mark."""
    return [n for n, line in enumerate(lines, 1) if MARK.search(line)]


def test_or_data(path):
    name = os.path.basename(path)
    return name.startswith(("test_", "test-")) or "/fixtures/" in "/" + path or "/evals/" in "/" + path


class NoPublishedGaps(unittest.TestCase):
    def test_mark_is_seen_and_prose_stays_silent(self):
        for row in ('    RESIDUAL = ["x"]', "KNOWN_GAPS = [", '{"cmd": "x", "known' '_gap": true}', "# Known gaps: these pass"):
            self.assertEqual(marked([row]), [1], row)
        for row in ("Residual: 1 T, replayed events", "# expect False = honest expected miss (a known gap, not a pass)",
                    "RESIDUAL runs it and still passes", "MISSED = ['L009']"):
            self.assertEqual(marked([row]), [], row)

    def test_repository_publishes_no_new_gap_rows(self):
        paths = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, check=True, capture_output=True, text=True).stdout.split("\0")
        found = []
        for path in filter(test_or_data, paths):
            full = os.path.join(ROOT, path)
            if not os.path.isfile(full):
                continue
            with open(full, errors="replace") as fh:
                hits = marked(fh)
            if len(hits) > ALLOWED.get(path, (0, 0))[0]:
                found += [f"{path}:{n}" for n in hits]
        self.assertEqual(found, [], "known gaps of a guard must not be published: keep these rows in private notes until repaired")

    def test_the_published_list_does_not_grow(self):
        for path, (_, most) in ALLOWED.items():
            with open(os.path.join(ROOT, path)) as fh:
                tree = ast.parse(fh.read())
            rows = sum(len(n.value.elts) for n in ast.walk(tree)
                       if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "RESIDUAL")
            self.assertLessEqual(rows, most, f"{path}: keep a newly found gap in private notes, not in this list")


if __name__ == "__main__":
    unittest.main()
