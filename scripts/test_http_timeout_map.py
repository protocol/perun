#!/usr/bin/env python3
"""http_timeout_map.py: positives exact, decoys that must stay silent, and the review_checks.sh --full row. Fictional code only."""
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

S = Path(__file__).resolve().parent.parent / ".claude/skills/deep-code-review/scripts"
ENV = dict(os.environ, PATH="/usr/bin:/bin:" + os.environ.get("PATH", ""))
R = "http-no-timeout"

POS = {
    "src/a.ts": ("export async function load(url: string) {\n  const r = await fetch(`https://api.example.com/${url}`);\n  return r.json();\n}\n", {(2, R)}),
    "src/b.js": ("const axios = require('axios');\nasync function f() {\n  return axios.get('https://api.example.com/x');\n}\nconst r = got('https://api.example.com/y');\n", {(3, R), (5, R)}),
    "lib/c.mjs": ("export const send = (b) => fetch('https://api.example.com/z', { method: 'POST', body: b });\n", {(1, R)}),
}
DECOYS = {
    "src/ok.ts": "const r = await fetch(u + '/x', { signal: AbortSignal.timeout(5000) });\nawait axios.get(u, { timeout: 3000 });\nawait got(u, { timeout: { request: 3000 } });\nawait fetch(u, { ...opts });\n",
    "src/wrap.ts": "export const f = (u, i) => fetch(u, i);\n",
    "src/rel.ts": "await fetch('/api/self');\n",
    "src/own.ts": "import { fetch } from './net';\nawait fetch(u + '/x');\n",
    "src/meth.ts": "class A {\n  async fetch(limit) { return 1; }\n}\n",
    "src/comment.ts": "// await fetch('https://api.example.com')\nconst s = \"fetch('https://api.example.com')\";\n",
    "src/ui.tsx": "'use client'\nawait fetch('https://api.example.com/x');\n",
    "src/page.ts": "const [a, setA] = useState(0);\nawait fetch('https://api.example.com/x');\n",
    "components/w.ts": "await fetch('https://api.example.com/x');\n",
    "tests/a.test.ts": "await fetch('https://api.example.com/x');\n",
    "py.py": "fetch('https://api.example.com/x')\n",
}


def scan(files):
    with tempfile.TemporaryDirectory() as t:
        for n, s in files.items():
            p = Path(t, n)
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(s)
        r = subprocess.run(["python3", "-I", str(S / "http_timeout_map.py"), t], capture_output=True, text=True, env=ENV)
        return {tuple(x.split("\t")[:3]) for x in r.stdout.splitlines()}, r.stderr


class HttpTimeoutMap(unittest.TestCase):
    def test_positives_exact(self):
        got, _ = scan({n: s for n, (s, _) in POS.items()})
        self.assertEqual(got, {(n, str(l), r) for n, (_, e) in POS.items() for l, r in e})

    def test_decoys_silent(self):
        got, err = scan(DECOYS)
        self.assertEqual(got, set())
        self.assertIn("0 leads", err)

    def test_no_source(self):
        self.assertIn("no source files", scan({"a.txt": "fetch('x')"})[1])

    def test_review_checks_full_row(self):
        with tempfile.TemporaryDirectory() as t:
            Path(t, "a.js").write_text(POS["lib/c.mjs"][0])
            for a in (["init", "-q"], ["add", "a.js"], ["-c", "user.email=a@example.com", "-c", "user.name=Acme", "commit", "-qm", "f"]):
                subprocess.run(["git", "-C", t, *a], check=True, capture_output=True, env=ENV)
            r = subprocess.run(["bash", str(S / "review_checks.sh"), "--full", "--repo", t], capture_output=True, text=True, env=dict(ENV, PATH="/usr/bin:/bin"))
        rows = [x for x in json.loads(r.stdout) if x["tool"] == "http-timeout"]
        self.assertEqual([(x["file"], x["line"], x["rule"]) for x in rows], [("a.js", 1, R)])


if __name__ == "__main__":
    unittest.main()
