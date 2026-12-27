"""cost_limit_map.py / attempt_limit_map.py per-handler pass on Go, Spring, Django and Next re-exports: costly or sign-in handlers with no limiter of their own flagged, limited and
clamped ones silent, a limiter on another route no cover, a module-level one a cover, plus a held-out probe in fresh idioms (Go gin, Kotlin Spring). Fixtures are fictional (acme, example.com)."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parent.parent
SK = ROOT / ".claude/skills/deep-code-review/scripts"
sys.path.insert(0, str(SK))
import attempt_limit_map as A  # noqa: E402
import cost_limit_map as C  # noqa: E402


def lines(files, tool):
    """{(file, line)} of the missing-* rows `tool` (A or C) reports for a fresh temp repo of files {path: text}."""
    with tempfile.TemporaryDirectory() as t:
        for rel, text in files.items():
            p = Path(t) / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text, encoding="utf-8")
        return {(f, ln) for f, ln, r, _ in tool.analyze(t)[0] if r.startswith("missing") or r == "unbounded-body"}


def at(text, needle):
    """1-based line of the first line of text that contains needle."""
    return next(i for i, x in enumerate(text.split("\n"), 1) if needle in x)


GO_MAIN = 'package main\nimport "net/http"\nfunc main() {\n\tmux := http.NewServeMux()\n\tmux.HandleFunc("/v1/ledger/export", exportLedger)\n\tmux.HandleFunc("/v1/blob", putBlob)\n\tmux.HandleFunc("/v1/rows", listRows)\n\tmux.HandleFunc("/auth/login", signIn)\n\tmux.HandleFunc("/auth/login-slow", signInSlow)\n}\n'
GO_H = '''package main

import ("io"; "net/http"; "strconv")

func exportLedger(w http.ResponseWriter, r *http.Request) {
	w.Write(dump())
}

func putBlob(w http.ResponseWriter, r *http.Request) {
	b, _ := io.ReadAll(r.Body)
	w.Write(b)
}

func listRows(w http.ResponseWriter, r *http.Request) {
	n, _ := strconv.Atoi(r.URL.Query().Get("limit"))
	if n > 50 {
		n = 50
	}
	w.Write(rows(n))
}

func signIn(w http.ResponseWriter, r *http.Request) {
	if r.FormValue("pass") != "x" {
		http.Error(w, "no", 401)
	}
}

func signInSlow(w http.ResponseWriter, r *http.Request) {
	if !allow(r.RemoteAddr) {
		http.Error(w, "slow", http.StatusTooManyRequests)
		return
	}
	_ = r.FormValue("pass")
}
'''
SPRING = '''package com.acme;

@RestController
class AcmeController {
    @GetMapping("/api/acme/orders/export")
    public String dump() { return all(); }

    @GetMapping("/api/acme/orders")
    public String page(@RequestParam int pageSize) { return rows(pageSize); }

    @GetMapping("/api/acme/orders/capped")
    public String capped(@RequestParam int pageSize) { return rows(Math.min(pageSize, 50)); }

    @PostMapping("/auth/login")
    public String login(@RequestParam String pass) { return pass; }

    @PostMapping("/auth/login-slow")
    public Object slow(@RequestParam String pass) {
        if (!allow(pass)) return ResponseEntity.status(429).build();
        return pass;
    }
}
'''
DJ_URLS = 'from django.urls import path\nfrom . import views\n\nurlpatterns = [\n    path("search-orders", views.find_orders),\n    path("orders-all", views.orders_all),\n    path("login", views.sign_in),\n    path("other", views.other),\n]\n'
DJ_VIEWS = '''from django.http import JsonResponse

def find_orders(request):
    return JsonResponse({})

def orders_all(request):
    return JsonResponse({"n": int(request.GET.get("limit", 0))})

def sign_in(request):
    return JsonResponse({"ok": request.POST.get("password") == "x"})

def other(request):
    if too_many(request):
        return JsonResponse({}, status=429)
'''
NEXT_ROUTE = "import { signIn } from '../../../lib/auth';\n\nexport const POST = signIn;\n"
NEXT_SLOW = "import { slow } from '../../../lib/auth';\n\nexport const POST = slow;\n"
NEXT_LIB = "export async function signIn(req: Request) {\n  const { password } = await req.json();\n  return Response.json({ ok: password === 'x' });\n}\n\nexport async function slow(req: Request) {\n  return new Response('no', { status: 429 });\n}\n"
EXPRESS_HELPER = '''const express = require('express');
const router = express.Router();
function throttle(max) {
  return (req, res, next) => (over(req, max) ? res.status(429).end() : next());
}
router.get('/all', (req, res) => { res.json({ take: Number(req.query.limit) }); });
router.post('/login', throttle(5), (req, res) => { res.json({ ok: req.body.password === 'x' }); });
'''
EXPRESS_GLOBAL = EXPRESS_HELPER.replace("const router = express.Router();", "const router = express.Router();\nrouter.use(throttle(100));")
GIN = '''package main

import "github.com/gin-gonic/gin"

func routes(r *gin.Engine, h *Handler) {
	r.POST("/api/v1/chat", h.Chat)
	r.GET("/api/v1/search", h.Find)
}

func (h *Handler) Chat(c *gin.Context) {
	c.JSON(200, h.llm.Ask(c.PostForm("prompt")))
}

func (h *Handler) Find(c *gin.Context) {
	c.JSON(200, h.db.Query(c.Query("q")))
}
'''
KOTLIN = '''package com.acme

@RestController
class StatsController {
    @GetMapping("/stats/export")
    fun csv(): String = dump()

    @GetMapping("/stats/list")
    fun list(@RequestParam pageSize: Int): String = rows(pageSize)

    @GetMapping("/stats/top")
    fun top(@RequestParam pageSize: Int): String = rows(minOf(pageSize, 20).coerceAtMost(20))
}
'''


class RateLimitHandlers(unittest.TestCase):
    def test_go(self):
        f = {"main.go": GO_MAIN, "handlers.go": GO_H}
        self.assertEqual(lines(f, C), {("handlers.go", at(GO_H, "func exportLedger")), ("handlers.go", at(GO_H, "func putBlob"))})
        self.assertEqual(lines(f, A), {("handlers.go", at(GO_H, "func signIn("))})

    def test_spring(self):
        f = {"src/AcmeController.java": SPRING}
        self.assertEqual({ln for _, ln in lines(f, C)}, {at(SPRING, '"/api/acme/orders/export"'), at(SPRING, '"/api/acme/orders")')})
        self.assertEqual({ln for _, ln in lines(f, A)}, {at(SPRING, '"/auth/login")')})

    def test_django(self):
        f = {"shop/urls.py": DJ_URLS, "shop/views.py": DJ_VIEWS}
        self.assertEqual(lines(f, C), {("shop/views.py", at(DJ_VIEWS, "def find_orders")), ("shop/views.py", at(DJ_VIEWS, "def orders_all"))})
        self.assertEqual(lines(f, A), {("shop/views.py", at(DJ_VIEWS, "def sign_in"))})

    def test_next_reexport_is_followed_to_the_function(self):
        f = {"app/auth/login-now/route.ts": NEXT_ROUTE, "app/auth/login-slow/route.ts": NEXT_SLOW, "lib/auth.ts": NEXT_LIB}
        self.assertEqual(lines(f, A), {("lib/auth.ts", at(NEXT_LIB, "function signIn"))})

    def test_helper_limiter_covers_only_the_routes_that_use_it(self):
        self.assertEqual({ln for _, ln in lines({"r.js": EXPRESS_HELPER}, C)}, {at(EXPRESS_HELPER, "'/all'")})
        self.assertEqual(lines({"r.js": EXPRESS_HELPER}, A), set())
        self.assertEqual(lines({"r.js": EXPRESS_GLOBAL}, C), set(), "a router-wide limiter covers every route")

    def test_held_out_probe_gin_and_kotlin(self):
        self.assertEqual({ln for _, ln in lines({"api.go": GIN}, C)}, {at(GIN, "func (h *Handler) Chat"), at(GIN, "func (h *Handler) Find")})
        self.assertEqual({ln for _, ln in lines({"src/Stats.kt": KOTLIN}, C)}, {at(KOTLIN, '"/stats/export"'), at(KOTLIN, '"/stats/list"')})


def far(files, tool=A):
    """The (file, line, message) package rows of `tool` for a fresh temp repo of files {path: text}: routes that rest only on limit code in another file."""
    with tempfile.TemporaryDirectory() as t:
        for rel, text in files.items():
            p = Path(t) / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text, encoding="utf-8")
        return [(f, ln, m) for f, ln, _, m in tool.analyze(t)[0] if "with no limit code of their own found: " in m]


def login(*paths, limit=""):
    """An Express file registering one POST route per path, each with the optional limiter argument `limit`."""
    return "".join('app.post("%s", %sasync (req, res) => res.json(req.body));\n' % (p, limit) for p in paths)


LIM = "const limiter = rateLimit({ max: 5 });\n"
TAIL = "; limit code elsewhere in this package: %s; check that it runs for them"


class LimitElsewhere(unittest.TestCase):
    def test_one_row_per_package_with_place_and_routes(self):
        got = far({"package.json": "{}", "src/a.js": login("/login", "/otp"), "src/mw.js": LIM})
        self.assertEqual(got, [("src/a.js", 1, "2 sign-in checks with no limit code of their own found: POST /login (src/a.js:1), POST /otp (src/a.js:2)" + TAIL % "src/mw.js:1 (limiter)")])

    def test_own_limiter_is_not_listed(self):
        self.assertEqual(far({"src/a.js": LIM + login("/login"), "src/b.js": LIM + login("/otp")}), [])
        got = far({"src/a.js": login("/login", limit="rateLimit(), ") + login("/otp"), "src/mw.js": LIM})
        self.assertEqual([m.split(" with ")[0] for _, _, m in got], ["1 sign-in check"])
        self.assertNotIn("/login", got[0][2])

    def test_two_packages_two_rows(self):
        got = far({"a/package.json": "{}", "a/a.js": login("/login"), "a/mw.js": LIM, "b/package.json": "{}", "b/a.js": login("/login"), "b/mw.js": LIM})
        self.assertEqual([f for f, _, _ in got], ["a/a.js", "b/a.js"])

    def test_registration_file_wins_over_an_earlier_stray_word(self):
        files = {"go.mod": "module acme\n", "internal/db/lock.go": "package db\n\nvar limiter = 1\n",
                 "internal/web/router.go": 'package web\n\nfunc Routes(r *Mux) {\n\tr.Use(limiter)\n\tr.Post("/login", signIn)\n\tr.Post("/search", search)\n}\n',
                 "internal/web/h.go": "package web\n\nfunc signIn(w W, r R) {\n}\n\nfunc search(w W, r R) {\n}\n"}
        self.assertEqual(far(files), [])
        self.assertEqual(far(files, C), [])

    def test_app_wide_line_first_429_after_a_word_import_last(self):
        got = far({"a.js": login("/login"), "b.ts": 'import { ThrottlerGuard } from "@nestjs/throttler";\n', "c.js": "const limiter = 1;\n",
                   "z.ts": "export const p = [{ provide: APP_GUARD, useClass: ThrottlerGuard }];\n"})
        self.assertTrue(got[0][2].endswith(TAIL % "z.ts:1 (ThrottlerGuard), c.js:1 (limiter), b.ts:1 (@nestjs/throttler)"), got)
        got = far({"a.js": 'app.post("/chat", async (req) => client.chat.completions.create(req.body));\n', "b.js": "const code = 429;\n", "c.js": "const limiter = 1;\n"}, C)
        self.assertTrue(got[0][2].endswith(TAIL % "c.js:1 (limiter), b.js:1 (429)"), got)

    def test_another_routes_limiter_is_no_place(self):
        files = {"a.js": login("/login"), "b.js": login("/signup", limit="rateLimit(), ")}
        self.assertEqual(far(files), [])
        self.assertEqual(lines(files, A), {("a.js", 1)})

    def test_long_lists_are_counted(self):
        files = {"a.js": login(*["/v%d/login" % i for i in range(23)]), **{"m%d.js" % i: LIM for i in range(7)}}
        msg = far(files)[0][2]
        self.assertIn("23 sign-in checks", msg)
        self.assertIn(", +3 more; limit code", msg)
        self.assertEqual(msg.count("(limiter)"), 5)
        self.assertIn(", +2 more files; check", msg)

    def test_credential_check_cleared_by_another_file(self):
        files = {"lib.py": "def ok(u, p):\n    return u.check_password(p)\n", "mw.py": "limiter = Limiter()\n"}
        self.assertEqual(far(files), [("lib.py", 2, "1 sign-in check with no limit code of their own found: credential check (lib.py:2)" + TAIL % "mw.py:1 (Limiter)")])

    def test_never_an_empty_place_list(self):
        files = {"urls.py": 'urlpatterns = [path("a/", views.a),\n    path("b/", ratelimit(views.b))]\n', "views.py": "def a(r):\n    return r.user.check_password(r.POST['p'])\n\n\ndef b(r):\n    return r\n"}
        self.assertTrue(far(files)[0][2].endswith(TAIL % "urls.py:2 (ratelimit)"), far(files))

    def test_allauth_login_is_limited_by_default(self):
        files = {"urls.py": 'urlpatterns = [path("accounts/login/", allauth_account_views.login)]\n', "mw.py": "limiter = Limiter()\n", "settings.py": "DEBUG = False\n"}
        self.assertEqual(far(files), [])
        self.assertEqual(len(far({**files, "settings.py": "ACCOUNT_RATE_LIMITS = False\n"})), 1)

    def test_summary_line_counts_them(self):
        with tempfile.TemporaryDirectory() as t:
            for name, text in (("a.js", login("/login")), ("mw.js", LIM)):
                (Path(t) / name).write_text(text, encoding="utf-8")
            r = subprocess.run([sys.executable, "-I", str(SK / "attempt_limit_map.py"), t], capture_output=True, text=True, check=True)
        self.assertIn("1 candidate files, 0 without attempt-limit evidence", r.stderr)
        self.assertTrue(r.stderr.strip().endswith(", 1 more rest only on limit code in another file"), r.stderr)


if __name__ == "__main__":
    unittest.main()
