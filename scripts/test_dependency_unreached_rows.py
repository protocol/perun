#!/usr/bin/env python3
"""--full rows for hosts that could not be reached, and audit_sweep.py classing them as it classes the rows they replace. No network."""
import contextlib, importlib.util, io, json, os, re, unittest

HERE = os.path.dirname(os.path.abspath(__file__))


def load(name):
    """Import a skill script by file name."""
    spec = importlib.util.spec_from_file_location(name, os.path.join(HERE, "..", ".claude/skills/deep-code-review/scripts", name + ".py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


dc, sweep = load("dependency_currency"), load("audit_sweep")
DNS = "NOT RUN: registry lookup failed (OSError: registry.npmjs.org: [Errno 8] nodename nor servname provided); currency unknown"
OPEN = "NOT RUN: registry lookup failed (OSError: registry.npmjs.org unreachable (circuit open after 3 failed connections)); currency unknown"
SLOW = "NOT RUN: registry lookup failed (OSError: registry.npmjs.org: timed out); currency unknown"
LATE = "NOT RUN: registry lookup failed (OSError: time budget exhausted before this lookup); currency unknown"
NEVER = "NOT RUN: time budget exhausted before this lookup"
OWN = ["NOT RUN: registry lookup failed (NotFound: https://registry.npmjs.org/a); currency unknown",
       "NOT RUN: registry lookup failed (OSError: https://registry.npmjs.org/a: HTTP 503); currency unknown",
       "NOT RUN: registry lookup failed (OSError: registry.npmjs.org: IncompleteRead: cut); currency unknown",
       "NOT RUN: image reference uses a variable that is not resolved here", "NOT RUN: SHA pin without a `# vX.Y.Z` comment; version unknown"]


def mk(file, name, note, line=0, kind="npm"):
    """One not-checked row."""
    return dc.row(file, name, kind, "not-checked", "1.0.0", note=note, line=line)


class T(unittest.TestCase):
    """unreached() and its callers."""

    def test_one_row_per_host_and_ecosystem(self):
        """First tries and the open circuit, over two files, are one row at the first member; other failures stay."""
        rows = [mk("b/lock", "z", DNS), mk("a/lock", "y", OPEN, 7), mk("a/lock", "x", DNS, 9), mk("b/lock", "y", OPEN)]
        rows += [mk("a/lock", f"own{i}", n) for i, n in enumerate(OWN)]
        out, rest = dc.unreached(rows)
        self.assertEqual(out, ["a/lock\t7\tnot-checked\tregistry.npmjs.org could not be reached: 3 npm packages in 2 files not checked "
                               "(first 3: y, x, z); currency unknown"])
        self.assertEqual([r["note"] for r in rest], OWN)

    def test_every_reason_stays(self):
        """Two reasons for one host are both named, once each; the open circuit adds none."""
        rows = [mk("lock", str(i), f"NOT RUN: registry lookup failed (OSError: registry.npmjs.org: {w}); currency unknown")
                for i, w in enumerate(("gaierror", "Tunnel connection failed: 407", "gaierror"))]
        (line,), _ = dc.unreached(rows + [mk("lock", "z", OPEN)])
        self.assertIn("could not be reached (Tunnel connection failed: 407; gaierror): 4 npm", line)

    def test_other_words_of_a_note_stay_out(self):
        """Words that are neither an error class nor a proxy status are not copied into the row."""
        note = "NOT RUN: registry lookup failed (OSError: registry.npmjs.org: proxy.example.com refused the sign-in); currency unknown"
        (line,), _ = dc.unreached([mk("lock", "a", note)])
        self.assertIn("could not be reached: 1 npm", line)
        self.assertNotIn("proxy.example.com", line)

    def test_the_row_claims_only_what_its_members_do(self):
        """An OSV outage leaves the vulnerability status unknown, a registry outage the currency; a mixed budget row says both."""
        osv = "NOT RUN: OSV lookup failed (OSError: api.osv.dev: timed out); vulnerability status unknown"
        late = "NOT RUN: OSV lookup failed (OSError: time budget exhausted before this lookup); vulnerability status unknown"
        for notes, tail in (([osv], "; vulnerability status unknown"), ([DNS], "; currency unknown"),
                            ([late, NEVER], "; currency unknown and vulnerability status unknown")):
            with self.subTest(notes=notes):
                (line,), _ = dc.unreached([mk("lock", str(i), n) for i, n in enumerate(notes)])
                self.assertEqual(line[line.rindex(";"):], tail)

    def test_sweep_classes_both_forms_alike(self):
        """cause(), env_gap(), not_installed() and the noise test agree on the member rows and on the row that replaces them."""
        def seen(file, text):
            x = {"tool": "dep-currency", "rule": "not-checked", "file": file, "message": text}
            return sweep.cause(text, file), bool(sweep.env_gap(x)), sweep.not_installed(x), text == sweep.NOISE
        for note, want in ((DNS, "lookup-failed"), (OPEN, "lookup-failed"), (SLOW, "timeout"), (LATE, "lookup-failed"), (NEVER, "other")):
            with self.subTest(note=note):
                r = mk("lock", "a", note)
                (line,), _ = dc.unreached([r])
                self.assertEqual(seen("lock", line.split("\t")[3]), seen("lock", dc.message(r)))
                self.assertEqual(seen("lock", dc.message(r))[0], want)

    def test_only_full_and_never_json(self):
        """Without --full the TSV is as before; --json is the same with and without it."""
        rows = [mk("lock", "a", DNS), mk("lock", "b", DNS)]
        def out(*args):
            dc.run = lambda *x: [dict(r) for r in rows]
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                dc.sys.stdin = io.StringIO("lock\n")
                dc.main(["--stdin", *args])
            return buf.getvalue()
        run, stdin = dc.run, dc.sys.stdin
        try:
            self.assertEqual(out().count("\n"), 2)
            self.assertEqual(out("--full").count("could not be reached"), 1)
            self.assertEqual(out("--full").count("\n"), 1)
            self.assertEqual(out("--json"), out("--json", "--full"))
        finally:
            dc.run, dc.sys.stdin = run, stdin


if __name__ == "__main__":
    unittest.main()
