"""csrf_cookie_map.py: handlers cleared only by a SameSite cookie are reported as one `csrf-samesite-only` row (issue 2744), and review_checks.sh rates it LOW. Fictional fixtures; one new file per feature."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parent.parent
SK = ROOT / ".claude/skills/deep-code-review/scripts"
sys.path.insert(0, str(SK))
import csrf_cookie_map as C  # noqa: E402

RULE = "csrf-samesite-only"


def app(*cookies, extra=()):
    """Express app: one GET per cookie call, then a POST without a check (line 2 after the cookies) and a POST that compares its own token."""
    out = ["const router = require('express').Router();"]
    for i, c in enumerate(cookies):
        out += ["router.get('/web/start%d', (req, res) => {" % i, "  " + c, "});"]
    out += ["router.post('/web/email', (req, res) => {", "  save(req.session.id, req.body.email);", "});",
            "router.post('/web/phone', (req, res) => {", "  if (req.get('x-csrf-token') !== req.cookies.csrf) return res.sendStatus(403);", "});"]
    return out + list(extra)


def cookie(site, name="'sid'"):
    """A fully flagged res.cookie call with the given SameSite value."""
    return "res.cookie(%s, 'x', { secure: true, httpOnly: true, sameSite: '%s' });" % (name, site)


def scan(files):
    """analyze() rows for a fresh temp repo built from {relative path: lines}."""
    with tempfile.TemporaryDirectory() as t:
        for rel, lines in files.items():
            (Path(t) / rel).write_text("\n".join(lines) + "\n", encoding="utf-8")
        return C.analyze(t)[0]


def only(rows):
    """The csrf-samesite-only rows."""
    return [r for r in rows if r[2] == RULE]


class SameSiteOnly(unittest.TestCase):
    def test_lax(self):
        got = scan({"app.js": app(cookie("lax"))})
        self.assertEqual([("app.js", 3, RULE)], [r[:3] for r in got])
        msg = got[0][3]
        self.assertTrue(msg.startswith("1 state-changing handler(s)"), msg)  # the handler with its own token is not counted
        for part in ("SameSite=Lax", "app.js:6 POST /web/email", "another subdomain", "GET route that changes state"):
            self.assertIn(part, msg)
        self.assertNotIn("dynamic", msg)

    def test_strict(self):
        msg = only(scan({"app.js": app(cookie("strict"))}))[0][3]
        self.assertIn("SameSite=Strict", msg)
        self.assertNotIn("GET route", msg)

    def test_csrf_layer_needs_no_row(self):
        self.assertEqual([], scan({"app.js": app(cookie("lax"), extra=["app.use(require('lusca').csrf());"])}))

    def test_session_cookie_without_samesite_keeps_todays_rows(self):
        got = scan({"app.js": app(cookie("lax"), "res.cookie('auth', 'x', { secure: true, httpOnly: true });")})
        self.assertEqual(["missing-cookie-flags", "missing-csrf-protection"], sorted(r[2] for r in got))

    def test_dynamic_name(self):
        self.assertIn("may not be the session cookie", only(scan({"app.js": app(cookie("lax", "NAME"))}))[0][3])

    def test_two_cookies_weakest_first(self):
        rows = only(scan({"app.js": app(cookie("strict"), cookie("lax"))}))
        self.assertEqual([("app.js", 6, RULE)], [r[:3] for r in rows])
        self.assertIn("1 more such cookie(s) not listed", rows[0][3])

    def test_java_cookie_row_is_at_add_cookie(self):
        java = ["@RestController", "class A {", '  @PostMapping("/web/start")', "  void start(HttpServletResponse res, HttpSession s) {", '    Cookie c = new Cookie("sid", "x");',
                "    c.setSecure(true); c.setHttpOnly(true);", '    c.setAttribute("SameSite", "Strict");', "    res.addCookie(c);", "  }", "}"]
        rows = only(scan({"A.java": java}))
        self.assertEqual([("A.java", 8)], [r[:2] for r in rows])
        self.assertIn("SameSite=Strict", rows[0][3])
        java[6] = java[6].replace("Strict", "None")
        self.assertIn("(for None every other site too)", only(scan({"A.java": java}))[0][3])

    def test_hub_rates_the_row_low(self):
        with tempfile.TemporaryDirectory() as t:
            (Path(t) / "app.js").write_text("\n".join(app(cookie("lax"))) + "\n", encoding="utf-8")
            env = dict(os.environ, PATH="/usr/bin:/bin", GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.com", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.com")
            for cmd in (["init", "-q"], ["add", "-A"], ["commit", "-qm", "x"]):
                subprocess.run(["git", *cmd], cwd=t, env=env, check=True)
            out = subprocess.run(["bash", str(SK / "review_checks.sh"), "--full"], cwd=t, capture_output=True, text=True, env=env, timeout=110).stdout
            rows = [r for r in json.loads(out) if r["tool"] == "csrf-cookie"]
            self.assertEqual([(RULE, "low")], [(r["rule"], r.get("severity")) for r in rows])


if __name__ == "__main__":
    unittest.main()
