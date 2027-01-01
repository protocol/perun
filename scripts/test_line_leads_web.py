"""Leads for a token kept in web storage and for data sent over plain http (line_leads.py)."""
import pathlib
import sys
import unittest

sys.dont_write_bytecode = True
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / ".claude/skills/deep-code-review/scripts"))
import line_leads  # noqa: E402


def rules(path, text):
    return [(number, rule) for number, rule, _ in line_leads.scan(path, text)]


class TokenInStorage(unittest.TestCase):
    def test_hits(self):
        for line in ('localStorage.setItem("accessToken", data.token);',
                     "sessionStorage.setItem('session', JSON.stringify(session))",
                     "window.localStorage[TOKEN_KEY] = value;",
                     "localStorage.jwt = res.body.jwt",
                     "localStorage.setItem(KEY, user.refresh_token)"):
            self.assertEqual(rules("web/a.ts", line), [(1, "token-in-web-storage")], line)

    def test_silent(self):
        for line in ('localStorage.setItem("theme", theme)', 'const t = localStorage.getItem("token")',
                     'localStorage.removeItem("token")', 'localStorage.setItem("csrfToken", csrf)',
                     'localStorage.setItem("csrf-token", value)', 'localStorage.setItem("xsrf-token", value)',
                     'sessionStorage.setItem("XSRF-TOKEN", value)',
                     'sessionStorage.setItem("sessionFilter", filter)', 'localStorage.setItem("maxTokens", n)',
                     'localStorage.setItem("tokenizer", name)', 'if (localStorage.token === x) {}'):
            self.assertEqual(rules("web/a.ts", line), [], line)
        self.assertEqual(rules("web/a.test.ts", 'localStorage.setItem("token", "t")'), [])


class PlainHttp(unittest.TestCase):
    def test_hits(self):
        for path, text in (("a.js", 'fetch("http://api.example.com/u", {\n  method: "POST",\n  body: form,\n});'),
                           ("a.js", 'axios.post("http://files.example.com/upload", form)'),
                           ("a.py", 'requests.get("http://api.example.com/v1", headers={"Authorization": key})'),
                           ("a.sh", 'curl -F file=@a.zip http://upload.example.com/'),
                           ("a.js", 'xhr.open("PUT", "http://203.0.113.5/u")')):
            self.assertEqual(rules(path, text), [(1, "plain-http-send")], text)

    def test_silent(self):
        for text in ('axios.post("http://localhost:3000/u", form)', 'axios.post("http://127.0.0.1/u", form)',
                     'axios.post("https://api.example.com/u", form)', 'axios.post("http://api:8000/u", form)',
                     'fetch("http://api.example.com/logo.png")', 'const ns = "http://www.w3.org/2000/svg";',
                     '<a href="http://example.com" data-x="1">x</a>'):
            self.assertEqual(rules("a.js", text), [], text)


if __name__ == "__main__":
    unittest.main()
