#!/usr/bin/env python3
"""Node, Python and Go versions named only in CI files, in dependency_currency.py. Every HTTP call is answered from the responses below (no network)."""
import importlib.util, json, os, tempfile, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("dc", os.path.join(HERE, "..", ".claude/skills/deep-code-review/scripts/dependency_currency.py"))
dc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(dc)
CYCLES = {"nodejs": [("24", False, "24.1.0"), ("22", False, "22.3.0"), ("18", "2025-04-30", "18.20.8")],
          "python": [("3.13", False, "3.13.1"), ("3.10", "2026-10-01", "3.10.19"), ("3.1", "2012-04-09", "3.1.5")],
          "go": [("1.25", False, "1.25.9"), ("1.20", "2024-02-06", "1.20.14")]}
CI = ".github/workflows/ci.yml"


def steps(*lines):
    """A workflow with one setup step whose `with:` block holds `lines`."""
    return "jobs:\n  t:\n    steps:\n      - uses: ./local\n        with:\n" + "".join(f"          {x}\n" for x in lines)


class T(unittest.TestCase):
    """Runtime rows for versions under `with:`."""

    def scan(self, files, down=False):
        """Run the detector over `files` and return its runtime rows; `down` fails every look-up."""
        def get(url, data=None, headers=None):
            """Answer the endoflife.date cycle lists from CYCLES."""
            for p, c in CYCLES.items():
                if not down and url.endswith(f"endoflife.date/api/{p}.json"):
                    return json.dumps([{"cycle": a, "eol": b, "latest": v} for a, b, v in c])
            raise OSError("unreachable (mock)")
        with tempfile.TemporaryDirectory() as d:
            for f, c in files.items():
                os.makedirs(os.path.dirname(os.path.join(d, f)), exist_ok=True)
                with open(os.path.join(d, f), "w") as fh:
                    fh.write(c)
            dc.net = dc.Net()
            dc.net.get = get
            return [r for r in dc.run(d, sorted(files), "2026-11-03") if r["kind"] == "runtime"]

    def test_ended_version_has_its_line_and_current_one_is_never_outdated(self):
        """Node 18 is one ended row at its line; 22 behind 24 is current."""
        (r,) = [x for x in self.scan({CI: steps("node-version: '18.x'")}) if x["status"] != "current"]
        self.assertEqual((r["status"], r["name"], r["current"], r["file"], r["line"]), ("eol", "node", "18", CI, 6))
        self.assertIn("named in a CI file", r["note"])
        (r,) = self.scan({CI: steps("node-version: 22")})
        self.assertEqual((r["status"], r["behind"], r["target"]), ("current", "", ""))

    def test_as_written(self):
        """Unquoted 3.10 stays 3.10; a comment and a leading v are dropped."""
        for line, want in (("python-version: 3.10", "3.10"), ("node-version: 18 # was 16", "18"), ('node-version: "v18"', "18"), ("go-version: 1.20.x", "1.20")):
            with self.subTest(line=line):
                self.assertEqual([r["current"] for r in self.scan({CI: steps(line)})], [want])

    def test_no_row(self):
        """Ranges, expressions, labels, lists, matrix entries and defaults are not read."""
        for v in ("'3.x'", "'3'", "3.13t", "3.14-dev", "pypy3.9"):
            self.assertEqual(self.scan({CI: steps(f"python-version: {v}")}), [], v)
        for v in (">=18", "^18", "18 || 20", "lts/*", "stable", "${{ x || '18' }}", "[16, 18]"):
            self.assertEqual(self.scan({CI: steps(f"node-version: {v}")}), [], v)
        self.assertEqual(self.scan({CI: steps("go-version: '1.x'", "go-version: ['1.20.x']")}), [])
        for txt in ("matrix:\n  include:\n    - node-version: 18\n  exclude:\n    - node-version: 18\n",
                    "on:\n  workflow_call:\n    inputs:\n      node-version:\n        default: '18'\n",
                    "env:\n  node-version: 18\n", "steps:\n  - with: { node-version: 18 }\n"):
            self.assertEqual(self.scan({CI: txt}), [], txt)

    def test_block_scalar_is_text(self):
        """A `with:` that a script writes is not a step; the real one after it is read."""
        for head in ("run: |", "run: >-", "run: |2+  # why"):
            txt = (f"jobs:\n  t:\n    steps:\n      - {head}\n          cat > a.yml <<X\n          - uses: actions/setup-node@v4\n            with:\n"
                   "              node-version: 12\n\n          X\n      - uses: ./local\n        with:\n          node-version: 18\n")
            with self.subTest(head=head):
                self.assertEqual([(r["current"], r["line"]) for r in self.scan({CI: txt})], [("18", 13)])

    def test_failed_lookup_names_its_own_file(self):
        """Without network a CI file keeps its own row, at its own line, so that --full can name the first and count all."""
        rows = self.scan({CI: steps("node-version: 18"), ".github/workflows/b.yml": steps("node-version: 22")}, down=True)
        self.assertEqual([(r["status"], r["file"], r["current"], r["line"]) for r in rows], [("not-checked", ".github/workflows/b.yml", "22", 6), ("not-checked", CI, "18", 6)])


if __name__ == "__main__":
    unittest.main()
