#!/usr/bin/env python3
"""Go standard library advisories for a pinned Go version in dependency_currency.py. Every HTTP call is answered from the responses below (no
network). The advisory ids are fictional."""
import importlib.util, json, os, sys, tempfile, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("dc", os.path.join(HERE, "..", ".claude/skills/deep-code-review/scripts/dependency_currency.py"))
dc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(dc)
J = json.dumps
OLD, NEW = "1.25.0", "1.25.9"  # NEW is the latest patch: no advisory applies to it
ROUTES = {
    "endoflife.date/api/go.json": J([{"cycle": "1.25", "eol": False, "latest": NEW}]),
    "library/golang/tags/" + NEW: J({"name": NEW}),
}
# Full records, as /v1/query returns them; two pages, so a reader that stops after the first one loses an advisory. There is no
# /v1/vulns/<id> route: the aliases must come from these records.
PAGES = {None: {"vulns": [{"id": "GO-2099-0001", "aliases": ["CVE-2099-1111"]}], "next_page_token": "p2"},
         "p2": {"vulns": [{"id": "GO-2099-0002"}]}}


class T(unittest.TestCase):
    """Runtime rows for Go against recorded responses."""

    def scan(self, files, down=(), kev=(), query=None):
        """Run the detector over `files`; hosts containing a `down` substring fail. Returns the rows and records the OSV queries in self.queries.
        `query(token)` replaces the OSV answer."""
        self.queries, self.asked = [], 0

        def get(url, data=None, headers=None):
            """Answer from ROUTES; OSV knows two advisories for stdlib at OLD."""
            if any(d in url for d in down):
                raise OSError("unreachable (mock)")
            if url.endswith("/v1/query"):
                q = json.loads(data)
                token = q.pop("page_token", None)
                if query:
                    self.asked += 1
                    if self.asked > 200:
                        raise KeyboardInterrupt  # not an Exception, so the lookup cannot swallow it
                    return query(token)
                if token is None:
                    self.queries.append(q)
                return J(PAGES[token] if q["package"]["name"] == "stdlib" and q["version"] == OLD else {})
            if "cisa.gov" in url:
                return J({"vulnerabilities": [{"cveID": c} for c in kev]})
            for k, v in ROUTES.items():
                if url.endswith(k):
                    return v
            raise dc.NotFound(url)
        with tempfile.TemporaryDirectory() as d:
            for f, c in files.items():
                with open(os.path.join(d, f), "w") as fh:
                    fh.write(c)
            dc.net = dc.Net()
            dc.net.get = get
            rows = dc.run(d, sorted(files), "2026-11-03")
        self.assertFalse([r for r in rows if "go_stdlib" in r], "internal marker must not reach the output")
        return rows

    def test_pinned_image_gets_one_security_row_with_a_count(self):
        """A golang image at an exact old patch is one `vulnerable` row that keeps the upgrade target."""
        (r,) = self.scan({"Dockerfile": f"FROM golang:{OLD}\n"})
        self.assertEqual((dc.rule_of(r), r["vulnerable"], r["target"]), ("vulnerable", ["GO-2099-0001", "GO-2099-0002"], f"golang:{NEW}"))
        self.assertIn("2 Go standard library advisories", r["note"])
        self.assertNotIn("suggested toolchain", r["note"])
        self.assertEqual(self.queries, [{"package": {"name": "stdlib", "ecosystem": "Go"}, "version": OLD}])

    def test_latest_patch_has_no_security_row(self):
        """The latest patch is asked about and has nothing."""
        (r,) = self.scan({"Dockerfile": f"FROM golang:{NEW}\n"})
        self.assertEqual((dc.rule_of(r), r["vulnerable"]), ("current", []))

    def test_failed_lookup_is_not_checked(self):
        """No OSV answer is never a clean row."""
        (r,) = self.scan({"Dockerfile": f"FROM golang:{NEW}\n"}, down=("api.osv.dev",))
        self.assertEqual((dc.rule_of(r), r["vulnerable"]), ("not-checked", None))
        self.assertIn("NOT RUN: OSV lookup failed", r["note"])

    def broken(self, query):
        """A lookup whose answer is `query(token)` ends as not-checked, never as a result."""
        try:
            (r,) = self.scan({"Dockerfile": f"FROM golang:{NEW}\n"}, query=query)
        except KeyboardInterrupt:
            self.fail("the page loop does not end")
        self.assertEqual((dc.rule_of(r), r["vulnerable"]), ("not-checked", None))
        self.assertIn("NOT RUN: OSV lookup failed", r["note"])

    def test_repeated_page_token_ends(self):
        """A page token that repeats does not loop without end."""
        self.broken(lambda token: J({"next_page_token": "same"}))

    def test_failed_second_page_is_not_a_result(self):
        """The first page alone is never reported as the full answer."""
        def query(token):
            if token:
                raise OSError("HTTP 500 (mock)")
            return J({"vulns": [{"id": "GO-2099-0001"}], "next_page_token": "p2"})
        self.broken(query)

    def test_answer_with_other_keys_is_a_failure(self):
        """A JSON answer that is not an OSV answer is not "no advisories"."""
        self.broken(lambda token: J({"code": 13, "message": "internal"}))

    def test_toolchain_line_is_checked_and_known_exploited_wins(self):
        """A go.mod toolchain line names a release, so it is asked; the `go` directive beside it is only a minimum."""
        rows = self.scan({"go.mod": f"module example.com/app\n\ngo {OLD}\n\ntoolchain go{OLD}\n"}, kev=("CVE-2099-1111",))
        by = {r["name"]: r for r in rows}
        self.assertEqual((dc.rule_of(by["go toolchain"]), by["go toolchain"]["kev"]), ("kev", ["CVE-2099-1111"]))
        self.assertIsNone(by["go directive"]["vulnerable"])
        self.assertIn("a newer installed Go is used instead", by["go toolchain"]["note"])

    def test_version_file_pin_is_checked(self):
        """`.tool-versions` names the release in use."""
        (r,) = self.scan({".tool-versions": f"golang {OLD}\n"})
        self.assertEqual(dc.rule_of(r), "vulnerable")

    def test_advisories_survive_a_failed_release_feed(self):
        """OSV is asked even when the end-of-life lookup fails."""
        (r,) = self.scan({"Dockerfile": f"FROM golang:{OLD}-alpine\n"}, down=("endoflife.date",))
        self.assertEqual((dc.rule_of(r), r["current"]), ("vulnerable", OLD))

    def test_floating_patch_is_not_asked(self):
        """A tag or a directive without an exact patch names no release, so nothing is claimed."""
        rows = self.scan({"Dockerfile": "FROM golang:1.25\n", "go.mod": f"module example.com/app\n\ngo {OLD}\n"})
        self.assertEqual((self.queries, [r["vulnerable"] for r in rows]), ([], [None, None]))

    def test_other_runtimes_are_not_asked(self):
        """An exact version of another runtime is never sent to OSV as Go's standard library."""
        self.scan({".tool-versions": "nodejs 20.1.0\n"})
        self.assertEqual(self.queries, [])


if __name__ == "__main__":
    sys.exit(unittest.main())
