#!/usr/bin/env python3
"""csrf_cookie_map.py: a Go cookie sent to another server (request.AddCookie, cookie jar SetCookies) is not a missing-cookie-flags row. Fictional fixtures."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / ".claude/skills/deep-code-review/scripts"))
import csrf_cookie_map as C  # noqa: E402


def rows(rel, text):
    return C.cookie_rows(rel, text)


class Outgoing(unittest.TestCase):
    def test_cookie_on_an_outgoing_request_or_jar_is_not_reported(self):
        for call in ('httpReq.AddCookie(&http.Cookie{Name: "session", Value: v})', 'cookieJar.SetCookies(u, []*http.Cookie{{Name: "session", Value: v}})',
                     'req.AddCookie(&http.Cookie{Name: "session", Value: v})',
                     'client.Jar.SetCookies(u, []*http.Cookie{{Name: "session", Value: v}})',
                     'jar.SetCookies(u, []*http.Cookie{\n\t\t&http.Cookie{Name: "token", Value: v},\n\t})'):
            self.assertEqual(rows("client.go", call + "\n"), [], call)

    def test_a_bracket_in_a_string_does_not_stretch_a_call(self):
        own = 'http.SetCookie(w, &http.Cookie{Name: "session", Value: v})\n'
        for first in ('req.AddCookie(&http.Cookie{Name: "upstream", Value: ":("})\n', 'req.AddCookie(mk("("))\n', "req.AddCookie(mk('('))\n",
                      'req.AddCookie(mk(`C:\\(`))\n', 'log.Print("use req.AddCookie( first")\n'):
            self.assertEqual(len(rows("h.go", first + own)), 1, first)
    def test_a_quote_in_a_regex_borrows_no_flags_from_the_next_cookie(self):
        js = ('app.get("/a", (req, res) => {\n  res.cookie("sid", v.replace(/\'/g, "x")); log(\'done\');\n'
              '  res.cookie("sid", w, {secure: true, httpOnly: true, sameSite: "lax"});\n});\n')
        self.assertEqual([ln for ln, _ in rows("app.js", js)], [2])

    def test_a_session_like_name_in_formatted_go_gives_a_row(self):
        for name in ("ssoCookie", "ssoid", "CASTGC", "mfaVerified", "smsOtp", "otpVerified", "rtCookie"):
            self.assertEqual(len(rows("h.go", 'http.SetCookie(w, &http.Cookie{Name: "%s", Value: v})\n' % name)), 1, name)

    def test_an_ordinary_name_gives_no_row(self):
        for name in ("refresh_interval", "last_access"):
            self.assertEqual(rows("app.js", 'res.cookie("%s", v);\n' % name), [], name)

    def test_our_own_cookies_still_report(self):
        for rel, text in (("h.go", 'http.SetCookie(w, &http.Cookie{Name: "session", Value: v})\n'),
                          ("h.go", 'req.AddCookie(other)\nhttp.SetCookie(w, &http.Cookie{Name: "session", Value: v})\n'),
                          ("h.go", 'c := &http.Cookie{Name: "session", Value: v}\nreq.AddCookie(c)\n'),
                          ("h.go", 'ctx.AddCookie(&http.Cookie{Name: "session", Value: v})\n'),
                          ("h.go", 'store.SetCookies(u, []*http.Cookie{{Name: "session", Value: v}})\n'),
                          ("H.java", 'Cookie c = new Cookie("session", v);\nresponse.addCookie(c);\n')):
            self.assertEqual(len(rows(rel, text)), 1, text)


if __name__ == "__main__":
    unittest.main()
