#!/usr/bin/env python3
"""line_leads `keyed-redirect`: a key in a custom header on a call that follows redirects."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / ".claude/skills/deep-code-review/scripts"))
import line_leads  # noqa: E402


def rows(path, text):
    """Line numbers of the `keyed-redirect` leads for one file."""
    return [number for number, rule, _ in line_leads.scan(path, text) if rule == "keyed-redirect"]


# Planted faults.
for path, text, line in [('api/client.ts', 'const res = await fetch(endpoint, {\n  headers: { "x-api-key": key },\n});', 2), ('api/client.mjs', 'const base = process.env.SERVICE_URL;\nfetch(`${base}/items`, { headers: { "x-app-token": token } });', 2), ('jobs/pull.py', 'headers = {"x-api-key": key}\nrequests.get(url, headers=headers)', 1)]:
    assert rows(path, text) == [line], (path, text, rows(path, text))
# Safe twins stay silent.
for path, text in [('api/client.ts', 'const res = await fetch(endpoint, {\n  headers: { "x-api-key": key },\n  redirect: "error",\n});'), ('jobs/pull.py', 'headers = {"x-api-key": key}\nrequests.get(url, headers=headers, allow_redirects=False)'), ('api/vendor.ts', 'const API = "https://api.example.com";\nfetch(`${API}/v1`, { headers: { "x-api-key": key } });'), ('api/vendor.ts', 'const url = `https://api.example.com/v1`;\nfetch(url, { headers: { "x-api-key": key } });'), ('jobs/pull.py', 'headers = {"x-api-key": key}\nhttpx.get(url, headers=headers)'), ('api/server.ts', 'const given = req.headers["x-api-key"];'), ('test/client.ts', 'fetch(url, { headers: { "x-api-key": key } });')]:
    assert rows(path, text) == [], (path, text)
print("OK")
