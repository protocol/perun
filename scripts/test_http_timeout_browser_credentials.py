#!/usr/bin/env python3
"""http_timeout_map.py: a fetch that sets the browser's `credentials` option is not a server call. Fictional fixtures."""
import sys
import unittest
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / ".claude/skills/deep-code-review/scripts"))
import http_timeout_map as H  # noqa: E402


def lines(text, rel="src/api.ts"):
    return [r[1] for r in H.scan_file(rel, text)]


class Credentials(unittest.TestCase):
    def test_browser_calls_are_not_listed(self):
        for q in ('"include"', "'same-origin'", "`include`"):
            self.assertEqual(lines("await fetch(url, {\n  method: 'POST',\n  credentials: %s,\n});\n" % q), [], q)

    def test_server_calls_still_report(self):
        for text in ("export default async function chat(req, res) {\n  await fetch(process.env.URL, { method: 'POST' });\n}\n",
                     "await fetch(url, { credentials: 'omit' });\n", "await fetch(url, { body: \"credentials: 'include'\" });\n",
                     "await fetch(url, { method: 'POST', body: JSON.stringify({ credentials: 'include' }) });\n",
                     "await fetch(url, { auth: { credentials: 'include' } });\n",
                     "await fetch(url); const o = { credentials: 'include' };\n",
                     "await fetch(a, { credentials: 'include' });\nawait fetch(b);\n"):
            self.assertEqual(len(lines(text, "api/chat.ts")), 1, text)

    def test_a_server_path_still_reports(self):
        text = "export async function GET() {\n  await fetch(process.env.API, { credentials: 'include' });\n}\n"
        for rel in ("server/api.ts", "src/server/x.js", "pages/api/chat.ts", "src/app/api/chat/route.ts", "app/route.js", "lib/session.server.ts"):
            self.assertEqual(len(lines(text, rel)), 1, rel)
        for rel in ("api/chat.ts", "src/app/page.tsx", "src/routes.ts", "observer/api.ts"):
            self.assertEqual(lines(text, rel), [], rel)


if __name__ == "__main__":
    unittest.main()
