#!/usr/bin/env python3
"""Two places where a map stayed silent for a weak reason: route_auth_map.py trusted a Next.js middleware it does not evaluate,
and migration_lock_map.py skipped a new index in a migration with other statements. Fictional sources only."""
import subprocess
import tempfile
import unittest
from pathlib import Path

S = Path(__file__).resolve().parent.parent / ".claude/skills/deep-code-review/scripts"
MW = "export function middleware(req) {\n  if (!req.cookies.get('t')) return new Response(null, { status: 401 });\n}\n"
ROUTE = "export async function %s() {\n  return Response.json({});\n}\n"
BASE = "CREATE TABLE orders (id int, status text, user_id int);\n"


def run(script, files, *flags):
    with tempfile.TemporaryDirectory() as t:
        for n, s in files.items():
            p = Path(t, n)
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(s)
        r = subprocess.run(["python3", "-I", str(S / script), *flags, t], capture_output=True, text=True, timeout=60)
        return r.stdout.splitlines()


def app(d):
    return {d + "middleware.ts": MW, d + "app/api/a/route.ts": ROUTE % "POST", d + "app/api/b/route.ts": ROUTE % "DELETE",
            d + "app/api/c/route.ts": ROUTE % "GET"}


class MiddlewareOnly(unittest.TestCase):
    def test_one_lead_for_each_middleware_file(self):
        out = run("route_auth_map.py", {**app("web/"), "admin/package.json": "{}", "admin/proxy.ts": MW, "admin/app/api/x/route.ts": ROUTE % "PUT"})
        self.assertIn("web/app/api/a/route.ts:1: MED: 2 handlers that accept a state-changing method count as protected only because of web/middleware.ts, whose conditions "
                      "this scan does not evaluate: read it once (first: web/app/api/a/route.ts:1, web/app/api/b/route.ts:1)", out)
        self.assertIn("admin/app/api/x/route.ts:1: MED: PUT /api/x auth=middleware; it counts as protected only because of admin/proxy.ts, whose conditions "
                      "this scan does not evaluate: read it once", out)
        self.assertIn("web/app/api/c/route.ts:1: INFO: GET /api/c auth=middleware", out)
        self.assertEqual(sum(": MED: " in x for x in out), 2)
        self.assertIn('"high": 0', out[-1])

    def test_each_is_unchanged(self):
        out = run("route_auth_map.py", app("web/"), "--each")
        self.assertIn("web/app/api/a/route.ts:1: INFO: POST /api/a auth=middleware", out)
        self.assertFalse([x for x in out if ": MED: " in x])

    def test_only_what_the_middleware_alone_clears(self):
        head = "import { cookies } from 'next/headers';\nimport { readToken } from './t';\nexport async function POST(req) {\n"
        no = "  if (!t) return new Response(null, { status: 401 });\n"
        on = "  return fetch('https://api.example.com/x', { method: 'POST', headers: { Authorization: `Bearer ${t}` } });\n}\n"
        for name, body, bare, behind in (("own 401", "  const t = req.headers.get('x-user');\n" + no + "  return Response.json({});\n}\n", "HIGH", "MED"),
                                         ("cookie passed on", "  const t = (await cookies()).get('session')?.value;\n" + on, "INFO", "INFO"),
                                         ("401, then a token passed on", "  const t = readToken(req);\n" + no + on, "INFO", "INFO")):
            for files, want in (({}, bare), ({"middleware.ts": MW}, behind)):  # without and with the middleware, which never makes a row worse
                out = run("route_auth_map.py", {**files, "app/api/a/route.ts": head + body})
                self.assertIn(": %s: POST /api/a " % want, out[0], (name, list(files)))

    def test_another_row_on_the_same_line_keeps_its_severity(self):
        out = run("route_auth_map.py", {"middleware.ts": MW, "app/api/a/route.ts": "import app from './app';\nexport const POST = app.post('/x', (c) => c.json({}));\n"})
        self.assertIn("app/api/a/route.ts:2: HIGH: POST /x auth=none", out)
        self.assertIn('"high": 1', out[-1])


class LongerMigration(unittest.TestCase):
    def rows(self, sql):
        return [x.split("\t") for x in run("migration_lock_map.py", {"migrations/001.sql": BASE, "migrations/002.sql": sql})]

    def test_one_row_for_each_file(self):
        got = self.rows("ALTER TABLE orders ADD note text;\nCREATE INDEX a ON orders (status);\nCREATE INDEX b ON orders (user_id);\n")
        self.assertEqual(got, [["migrations/002.sql", "2", "sql-index-not-concurrent",
                                "2 index build(s) without CONCURRENTLY in a migration of several statements (first on orders): PostgreSQL blocks writes to the table "
                                "while each one builds, and until the migration ends when it runs in one transaction; use CONCURRENTLY, one index per migration"]])

    def test_begin_counts_and_single_statement_keeps_its_words(self):
        self.assertIn("1 index build(s)", self.rows("BEGIN;\nCREATE INDEX a ON orders (status);\nCOMMIT;\n")[0][3])
        self.assertEqual(self.rows("CREATE INDEX a ON orders (status);\n")[0][3], "CREATE INDEX without CONCURRENTLY blocks writes to orders while it builds")

    def test_silent_as_before(self):
        for sql in ("SET lock_timeout = '5s';\nCREATE INDEX a ON orders (status);\n",
                    "CREATE TABLE t (id int);\nCREATE INDEX a ON t (id);\n",
                    "DROP TABLE orders;\nCREATE TABLE orders (id int);\nCREATE INDEX a ON orders (id);\n",
                    "SELECT 1;\nCREATE INDEX CONCURRENTLY a ON orders (status);\n",
                    "SELECT 1;\nCREATE INDEX a ON elsewhere (status);\n"):
            self.assertEqual(self.rows(sql), [], sql)


if __name__ == "__main__":
    unittest.main()
