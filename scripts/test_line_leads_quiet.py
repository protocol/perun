"""line_leads.py: one look-up per needle and block, and no web-storage or plain-http lead where nothing is stored or sent."""
import pathlib
import sys
import unittest
from unittest import mock

sys.dont_write_bytecode = True
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / ".claude/skills/deep-code-review/scripts"))
import line_leads  # noqa: E402

FIRES = (
    "localStorage.setItem('token', value)",
    "localStorage.setItem('access_token', value)",
    "localStorage.setItem('refreshToken', value)",
    "localStorage.setItem('jwt', value)",
    "localStorage.setItem(themeKey, accessToken)",
    "localStorage.token = null; localStorage.setItem('jwt', value)",
    "localStorage.token = '' + value",
    "localStorage.setItem('token', value) // keep",
    "fetch('http://example.com/u', {method: 'POST', body: form})",
    "curl -d a=1 http://example.com/u # send",
)
SILENT = (
    "localStorage.setItem('token', null)",
    "localStorage.setItem('token', '')",
    "localStorage.token = null;",
    'sessionStorage["jwt"] = ""',
    "localStorage.removeItem('token')",
    "localStorage.setItem('design-tokens', theme)",
    "localStorage.setItem('tokenColor', colour)",
    "localStorage.setItem('showPassword', 'true')",
    "localStorage.setItem('password-reset-banner-dismissed', '1')",
    "// localStorage.setItem('token', value)",
    " * localStorage.setItem('token', value)",
    "go(); /* localStorage.jwt = value */",
    "// never fetch('http://example.com/u', {method: 'POST'})",
    "go() // fetch('http://example.com/u', {method: 'POST'})",
    "# curl -d a=1 http://example.com/u",
)


class WebLeads(unittest.TestCase):
    def test_table(self):
        for text, fires in [(t, 1) for t in FIRES] + [(t, 0) for t in SILENT]:
            with self.subTest(text):
                found = list(line_leads.scan("web/a.js", text))
                self.assertEqual(len(found), fires, found)
                self.assertTrue(all(" may " in message for _, _, message in found), found)


class OneLookUpPerNeedle(unittest.TestCase):
    def test_counted(self):
        text = "".join(f"  assert(s.indexOf('a{i % 50}') < s.indexOf('b'));\n" for i in range(200))
        with mock.patch.object(line_leads, "_found", wraps=line_leads._found) as look, \
                mock.patch.object(line_leads, "_ordered", wraps=line_leads._ordered) as read:
            rows = list(line_leads.absent_passes("tests/a.test.js", text))
        self.assertEqual(len(rows), 200)
        self.assertEqual(look.call_count, 50)
        self.assertLessEqual(read.call_count, 201)  # each line is read once, not once per needle


if __name__ == "__main__":
    unittest.main()
