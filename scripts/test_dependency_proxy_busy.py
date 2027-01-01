"""A proxy that answers CONNECT with 429 or 502 is busy, not refusing: the lookup is retried and the next one still asks. 403 and 407 are refusals: after the tries of one lookup they are the answer for every later one. No network."""
import importlib.util, types, urllib.error
from pathlib import Path

p = Path(__file__).resolve().parents[1] / ".claude/skills/deep-code-review/scripts/dependency_currency.py"
s = importlib.util.spec_from_file_location("dc", p)
dc = importlib.util.module_from_spec(s)
s.loader.exec_module(dc)
dc.BACKOFF = .01
now = [0.0]  # a clock of its own: only the waits move it, so a busy computer changes nothing
dc.time = types.SimpleNamespace(time=lambda: now[0], sleep=lambda s: now.__setitem__(0, now[0] + s))

for status, tries in (("403 Forbidden", dc.TRIES), ("407 Proxy Authentication Required", dc.TRIES), ("429 Too Many Requests", 2 * dc.TRIES), ("502 Bad Gateway", 2 * dc.TRIES)):
    calls = []

    def refuse(req, **kw):
        calls.append(req.full_url)
        raise urllib.error.URLError(OSError("Tunnel connection failed: " + status))

    dc.urllib.request.urlopen = refuse
    net = dc.Net()
    for path in ("a", "b"):
        try:
            net.get("https://example.com/" + path)
        except OSError:
            pass
    assert len(calls) == tries, (status, len(calls))
print("ok: only a repeated refusal is the answer for every later lookup")
