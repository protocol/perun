"""The package row of attempt_limit_map.py and cost_limit_map.py ("... with no limit code of their own found: ..."): review_checks.sh shows it when no file is a candidate, a route with its
own framework limiter or in a limited Go group is not listed, a file name cannot stop the script, and the repeat audit knows a moved row again. Fixtures are fictional (acme)."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.dont_write_bytecode = True
SK = Path(__file__).resolve().parent.parent / ".claude/skills/deep-code-review/scripts"
sys.path[:0] = [str(SK), str(Path(__file__).resolve().parent)]
import attempt_limit_map as A  # noqa: E402
import audit_sweep  # noqa: E402
import cost_limit_map as C  # noqa: E402
from test_cost_limit_map import write  # noqa: E402
from test_rate_limit_handlers import LIM, far, login  # noqa: E402

STRAY = {"zz/x.go": "package zz\n\nvar rateLimit = 5\n", "zz/x.js": LIM, "zz/x.php": "<?php\n$rateLimit = 5;\n", "zz/x.py": "rate_limit = 5\n"}  # limit code in another file, for every language
OWN = {  # a sign-in and a costly route, each with the limiter that its framework documents for one route
    "Laravel": {"web.php": "<?php\nRoute::post('/login', [Login::class, 'in'])->middleware('throttle:login');\nRoute::get('/export', [Export::class, 'all'])\n    ->middleware('throttle:6,1');\n"},
    "Laravel class": {"web.php": "<?php\nRoute::post('/login', [Login::class, 'in'])->middleware(ThrottleRequests::using('login'));\nRoute::get('/export', [Export::class, 'all'])->middleware(ThrottleRequests::class);\n"},
    "NestJS": {"a.controller.ts": "@Controller('auth')\nexport class A {\n  @Throttle({ default: { limit: 3, ttl: 60000 } })\n  @Post('login')\n  login(@Body() body: { password: string }) {\n    return bcrypt.compare(body.password, h);\n  }\n\n"
                                  "  @Throttle(3, 60)\n  @Get('export')\n  all() {\n    return rows();\n  }\n}\n"},
    "DRF": {"urls.py": "urlpatterns = [\n    path('login/', LoginView.as_view()),\n    path('export/', ExportView.as_view()),\n]\n",
            "views.py": "class LoginView(APIView):\n    throttle_scope = 'login'\n\n    def post(self, request):\n        return ok(request.user.check_password(request.data['password']))\n\n\n"
                        "class ExportView(APIView):\n    throttle_classes = [ExportThrottle]\n\n    def get(self, request):\n        return rows()\n"},
    "go-chi": {"r.go": "package main\n\nfunc routes(r chi.Router) {\n\tr.With(httprate.LimitByIP(5, time.Minute)).Post(\"/login\", login)\n\tr.With(httprate.LimitByIP(5, time.Minute)).Get(\"/export\", all)\n}\n\n"
                       "func login(w W, r R) {\n\tcheck(r.FormValue(\"password\"))\n}\n\nfunc all(w W, r R) {\n}\n"},
}


class PackageRow(unittest.TestCase):
    def test_the_hub_shows_the_row_when_no_file_is_a_candidate(self):
        env = dict(os.environ, PATH="/usr/bin:/bin", REVIEW_OFFLINE="1")
        with tempfile.TemporaryDirectory() as t:
            write(t, {"web.go": "package web\n\nfunc Routes(r *Mux) {\n\tr.Post(\"/login\", signIn)\n}\n\nfunc signIn(w W, r R) {\n}\n", "lock.go": "package web\n\ntype Job struct {\n\tLockedUntil int64\n}\n"})
            for a in (["init", "-q"], ["add", "-A"], ["-c", "user.email=a@example.com", "-c", "user.name=Acme", "commit", "-qm", "fixture"]):
                subprocess.run(["git", "-C", t, *a], check=True, capture_output=True, env=env)
            r = subprocess.run(["bash", str(SK / "review_checks.sh"), "--full", "--repo", t], capture_output=True, text=True, env=env)
        got = [(x["file"], x["line"], x["rule"]) for x in json.loads(r.stdout) if x["tool"] == "attempt-limit"]
        self.assertEqual(got, [("web.go", 7, "missing-attempt-limit")], r.stderr)
        self.assertIn("attempt-limit: 0 candidate files, 0 without attempt-limit evidence; silence is not proof of an attempt limit, 1 more rest only on limit code in another file", r.stderr)

    def test_a_route_with_its_own_framework_limiter_is_not_listed(self):
        for name, files in OWN.items():
            for tool in (A, C):
                with self.subTest(name, tool=tool.__name__):
                    self.assertEqual(far({**STRAY, **files}, tool), [])

    def test_a_throttle_that_is_not_on_the_route_does_not_hide_it(self):
        web = "<?php\nRoute::middleware('throttle:60,1')->group(function () {\n    Route::get('/export', [Export::class, 'all']);\n});\nRoute::post('/login', [Login::class, 'in']);\n"
        nest = OWN["NestJS"]["a.controller.ts"].replace("  @Throttle({ default: { limit: 3, ttl: 60000 } })\n", "")
        for what, name, text, line in (("group of other routes", "web.php", web, 5), ("other handler, sign-in route", "a.ts", nest, 3), ("other handler, credential check", "a.ts", nest.replace("'login'", "'start'"), 5),
                                       ("a word that is no limiter", "a.js", login("/login", limit="mode('throttle'), "), 1)):
            with self.subTest(what):
                self.assertEqual([(f, ln) for f, ln, _ in far({**STRAY, name: text})], [(name, line)])

    def test_a_go_group_limiter_covers_only_its_group_also_for_handlers_of_another_file(self):
        files = {**STRAY, "h/h.go": "package h\n\nfunc ExportA(c *gin.Context) {\n}\n\nfunc ExportB(c *gin.Context) {\n}\n",
                 "r.go": "package main\n\nfunc routes(e *gin.Engine) {\n\ta := e.Group(\"/a\")\n\ta.Use(RateLimit())\n\ta.GET(\"/export\", h.ExportA)\n\tb := e.Group(\"/b\")\n\tb.GET(\"/export\", h.ExportB)\n}\n"}
        with tempfile.TemporaryDirectory() as t:
            write(t, files)
            got = [(f, ln, r, m.split("; ")[0]) for f, ln, r, m in C.analyze(t)[0]]
        found = "export endpoint: limit code found (rateLimit at zz/x.go:3)"  # the evidence rows stay as they were before the package row
        self.assertEqual(got, [("h/h.go", 3, "cost-limit-evidence", found), ("h/h.go", 6, "cost-limit-evidence", found),
                               ("h/h.go", 6, "missing-cost-limit", "1 costly route with no limit code of their own found: GET /b/export (h/h.go:6)")])

    def test_a_file_name_cannot_stop_the_script(self):
        with tempfile.TemporaryDirectory() as t:
            write(t, {"a.js": login("/login"), "x with no limit code of their own found: y.js": LIM})
            r = subprocess.run([sys.executable, "-I", str(SK / "attempt_limit_map.py"), t], capture_output=True, text=True)
        self.assertEqual((r.returncode, len(r.stdout.splitlines())), (0, 2), r.stderr)
        self.assertTrue(r.stderr.strip().endswith(", 1 more rest only on limit code in another file"), r.stderr)

    def test_the_repeat_audit_knows_a_moved_row(self):
        def key(files): return [audit_sweep.norm("missing-attempt-limit: " + m) for _, _, m in far(files)]
        first = key({"a.js": login("/login", "/otp"), "mw.js": LIM})
        self.assertEqual(key({"a.js": "// moved\n" + login("/login", "/otp"), "mw.js": "// moved\n" + LIM, "new.js": LIM}), first)
        self.assertNotEqual(key({"a.js": login("/login", "/otp", "/mfa"), "mw.js": LIM}), first)

    def test_a_limiter_taken_away_does_not_hide_the_route(self):
        removed = {
            "Laravel": {"web.php": "<?php\nRoute::post('/login', [Login::class, 'in'])->withoutMiddleware('throttle:api');\n"},
            "Laravel, two lines": {"web.php": "<?php\nRoute::post('/login', [Login::class, 'in'])\n    ->withoutMiddleware(['auth', ThrottleRequests::class]);\n"},
            "DRF": {"urls.py": "urlpatterns = [\n    path('login/', LoginView.as_view()),\n]\n",
                    "views.py": "class LoginView(APIView):\n    throttle_classes = []\n\n    def post(self, request):\n        return ok(request.user.check_password(request.data['password']))\n"},
        }
        for name, files in removed.items():
            with self.subTest(name):
                self.assertEqual([m.split(" with ")[0] for _, _, m in far({**STRAY, **files})], ["1 sign-in check"])

    def test_the_repeat_audit_leaves_a_row_of_another_rule_alone(self):
        row = "other-rule: x with no limit code of their own found: (a.js:3); limit code elsewhere in this package: b.js:1 (x).js is large"
        self.assertEqual(audit_sweep.norm(row), row)


class Places(unittest.TestCase):
    """Which places and routes the package row names."""

    def places(self, files, tool=A):
        return [m.split("in this package: ")[1].split("; ")[0] for _, _, m in far(files, tool)]

    def test_the_own_file_of_a_listed_route_is_no_place(self):
        self.assertEqual(self.places({"a.js": login("/login") + 'app.post("/x", rateLimit(), h);\n', "mw.js": LIM}), ["mw.js:1 (limiter)"])

    def test_the_line_before_makes_a_line_app_wide(self):
        files = {"a.js": login("/login"), "b.js": "const limiter = 1;\n", "z.ts": "const p = [{ provide: APP_GUARD,\n  useClass: ThrottlerGuard }];\n"}
        self.assertEqual(self.places(files), ["z.ts:2 (ThrottlerGuard), b.js:1 (limiter)"])

    def test_places_stay_inside_the_package(self):
        for tool, route in ((A, login("/login")), (C, 'app.post("/chat", async (req) => client.chat.completions.create(req.body));\n')):
            with self.subTest(tool=tool.__name__):
                files = {"a/package.json": "{}", "a/a.js": route, "a/mw.js": LIM, "b/package.json": "{}", "b/x.js": LIM}
                self.assertEqual(self.places(files, tool), ["a/mw.js:1 (limiter)"])

    def test_a_handler_with_a_password_check_is_listed_once(self):
        got = far({"a.js": 'app.post("/login", async (req, res) => bcrypt.compare(req.body.password, h));\n', "mw.js": LIM})
        self.assertEqual([m.split(" with ")[0] for _, _, m in got], ["1 sign-in check"])

    def test_a_password_check_registered_with_a_limiter_is_not_listed(self):
        files = {"urls.py": 'urlpatterns = [path("a/", views.a, {"x": ratelimit})]\n', "views.py": "def a(r):\n    return r.user.check_password(r.POST['p'])\n"}
        self.assertEqual(far(files), [])

    def test_a_file_with_a_missing_row_gets_no_second_row(self):
        files = {"a.js": 'app.post("/login", async (req, res) => bcrypt.compare(req.body.password, h));\n', "b.js": 'app.post("/x", async (req, res) => {\n  rateLimit();\n});\n'}
        self.assertEqual(far(files), [])


if __name__ == "__main__":
    unittest.main()
