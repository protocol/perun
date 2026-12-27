#!/usr/bin/env python3
"""dynamic_probe.py [--rate-endpoint PATH] [--burst N] [--data JSON] BASE_URL — opt-in dynamic probes of a LOCAL running app.

Refuses (exit 2) any host but localhost / 127.0.0.1, userinfo, or a non-http(s) scheme. Never follows redirects.
Probes: malformed percent-encoding and oversized inputs (any 5xx is a finding), missing rate limiting (burst on
--rate-endpoint; without it that probe is not-checked), security headers, open redirect.
Every probe sends GET, except that --data JSON makes the rate-limit burst POST that body (real side effects: mail, records,
cost). A rate verdict speaks only about the method sent: a burst answered only with statuses that stop before the limited
step (UNREACHED) is not-checked.
Prints a JSON array in the review_checks.sh row shape: {file,line,rule,message,text,tool}; rule is a finding id,
`clean` or `not-checked`. A clean row proves only what was probed. Read references/dynamic-probe.md before use.
"""
import http.client, json, ssl, sys
from urllib.parse import urlsplit

TOOL = "dynamic_probe"
SECURITY_HEADERS = ("content-security-policy", "x-content-type-options", "referrer-policy")  # always expected; header_config.py reads this list too
rows = []
# statuses that, when every answer has one, show the burst never got to the step a limiter guards (401 to a POST does reach it)
UNREACHED = {"GET": {301, 302, 303, 307, 308, 401, 403, 404, 405}, "POST": {400, 403, 404, 405, 415, 422}}


def row(path, rule, msg):
    rows.append({"file": path, "line": 0, "rule": rule, "message": msg, "text": f"{rule}: {msg}", "tool": TOOL})


def req(base, path, data=None):
    """GET raw path, or POST the JSON bytes `data` to it (no normalisation, no redirects) -> (status, headers) or None when
    the connection fails."""
    https = base.scheme == "https"
    cls = http.client.HTTPSConnection if https else http.client.HTTPConnection
    kw = {"context": ssl._create_unverified_context()} if https else {}  # localhost self-signed certs
    try:
        c = cls(base.hostname, base.port, timeout=5, **kw)
        c.request("GET", path) if data is None else c.request("POST", path, data, {"Content-Type": "application/json"})
        r = c.getresponse()
        r.read(1024)
        return r.status, {k.lower(): v for k, v in r.getheaders()}
    except (OSError, http.client.HTTPException):
        return None


def probe_inputs(b):
    cases = ["/%", "/%zz", "/%E0%A4%A", "/?q=%", "/?q=%zz", "/?q=%C0%AF", "/" + "a" * 10000, "/?q=" + "a" * 100000]
    bad = dropped = 0
    for p in cases:
        r = req(b, p)
        if r is None:
            dropped += 1
        elif r[0] >= 500:
            bad += 1
            row(p[:60], "server-error", f"GET returned {r[0]} for malformed or oversized input")
    if dropped:
        row("/", "not-checked", f"malformed/oversized inputs: {dropped} of {len(cases)} GET requests dropped, reset or timed out")
    elif bad == 0:
        row("/", "clean", f"no 5xx across {len(cases)} malformed/oversized GET inputs")


def probe_rate(b, ep, n, data=None):
    """Burst of n requests to ep: GET, or POST when `data` is given (each POST runs the handler for real)."""
    m = "GET" if data is None else "POST"
    if not ep:
        return row("", "not-checked", "rate limit: pass --rate-endpoint PATH (sends GET; add --data JSON to send POST)")
    res = [req(b, ep, data) for _ in range(n)]
    codes = [r[0] for r in res if r]
    dropped = res.count(None)
    seen = sorted(set(codes))
    if 429 in codes:
        row(ep, "clean", f"429 seen within {n} {m} requests ({m} only)")
    elif dropped:
        row(ep, "not-checked", f"rate limit: {dropped} of {n} {m} requests dropped, reset or timed out, no 429")
    elif set(codes) <= UNREACHED[m]:
        to = sorted({r[1].get("location", "").split("#")[0].split("?")[0][:80] for r in res if r[0] < 400} - {""})[:3]  # path only: the rest can hold a token
        why = ("a redirect is often the sign-in page, but a redirect or a 404 can be the app's own answer: then no limit stopped this burst; for a POST endpoint add --data JSON" if data is None
               else "the request may have been refused before the limited step; check the path and the --data body")
        row(ep, "not-checked", f"rate limit: all {n} {m} requests got {seen}{' (redirect to ' + ', '.join(to) + ')' if to else ''}, so probably no limit was tested; {why}")
    else:
        row(ep, "no-rate-limit", f"{n} rapid {m} requests, no 429 (statuses seen: {seen}); {m} only")


def probe_headers(b):
    r = req(b, "/")
    if not r:
        return row("/", "not-checked", "security headers: GET / unreachable")
    h = r[1]
    want = list(SECURITY_HEADERS)
    if "frame-ancestors" not in h.get("content-security-policy", ""):
        want.append("x-frame-options")
    if b.scheme == "https":
        want.append("strict-transport-security")
    miss = [w for w in want if w not in h]
    for m in miss:
        row("/", "missing-header", f"{m} absent from GET /")
    if not miss:
        row("/", "clean", "expected security headers present on GET /")


def probe_redirect(b):
    evil, hit, dropped = "https://evil.example.com", 0, 0
    for k in ("next", "url", "redirect", "redirect_uri", "return", "returnTo", "dest", "continue"):
        r = req(b, f"/?{k}={evil}")
        dropped += r is None
        loc = r[1].get("location", "") if r and 300 <= r[0] < 400 else ""
        if loc.startswith((evil, "//evil.example.com")):
            hit += 1
            row(f"/?{k}=", "open-redirect", f"GET returned {r[0]} with a Location that echoes the attacker URL")
    if dropped:
        row("/", "not-checked", f"open redirect: {dropped} GET requests dropped, reset or timed out")
    elif not hit:
        row("/", "clean", "no redirect to an off-site URL via common params (only GET / probed)")


def main(argv):
    ep, n, data, args = "", 30, None, list(argv)
    while len(args) > 1 and args[0] in ("--rate-endpoint", "--burst", "--data"):
        flag, val = args[0], args[1]
        args = args[2:]
        if flag == "--rate-endpoint":
            ep = val
        elif flag == "--data":
            try:
                json.loads(val)
            except ValueError:
                print("usage: --data needs a JSON value", file=sys.stderr)
                return 2
            data = val.encode("utf-8", "surrogateescape")
        else:
            try:
                n = int(val)
                assert n > 0 and val.isascii()
            except (ValueError, AssertionError):
                print("usage: --burst needs a positive ASCII integer", file=sys.stderr)
                return 2
            n = min(n, 500)
    if len(args) != 1:
        print("usage: dynamic_probe.py [--rate-endpoint PATH] [--burst N] [--data JSON] BASE_URL", file=sys.stderr)
        return 2
    try:
        b = urlsplit(args[0])
        b.port
    except ValueError:
        print("REFUSED: bad URL", file=sys.stderr)
        return 2
    if b.scheme not in ("http", "https") or b.username or b.password or b.hostname not in ("localhost", "127.0.0.1"):
        print("REFUSED: base URL must be http(s)://localhost or 127.0.0.1, no userinfo", file=sys.stderr)
        return 2
    if ep and not ep.startswith("/"):
        print("REFUSED: --rate-endpoint must start with /", file=sys.stderr)
        return 2
    if data is not None:
        if not ep:
            print("usage: --data needs --rate-endpoint PATH", file=sys.stderr)
            return 2
        print(f"WARNING: --data sends {n} POST requests to {ep}. Each one can send real mail or SMS, create records or cost money; "
              "use a disposable instance with test keys.", file=sys.stderr)
    probe_inputs(b), probe_rate(b, ep, n, data), probe_headers(b), probe_redirect(b)
    print(json.dumps(rows, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
