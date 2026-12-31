#!/usr/bin/env python3
"""post_deploy_check.py — G9 production verify: GET the declared health/smoke URLs after a deploy; on a failure run the declared rollback.

WHY: G9 ("served SLOs; rollback on breach") was prose only. This is the check that runs after a deploy lands, so the run that deployed stops.

Config (`--config FILE`, JSON): {"urls": ["https://app.example.com/health", ...], "timeout": 10, "attempts": 3, "interval": 5, "expected_status": [200, 204],
"rollback": ["deploy-tool", "rollback", "--to", "previous"], "rollback_timeout": 600, "platform_rollback": false}.
`urls` is required (http/https only). A URL passes if any of `attempts` GETs (default 3, a positive int) meets the status, `interval` seconds apart
(default 5, >= 0), so a warm-up blip after a deploy does not roll back a healthy release; it fails only after every attempt fails.
`rollback_timeout` defaults to 600 s: a timeout KILLS the rollback mid-run and exits 3, so size it for the slowest real rollback. `expected_status` defaults to any 2xx. `rollback` is an argv list run without a shell; it is required unless
`"platform_rollback": true`, which means the host rolls back itself: the script then only verifies and reports and never runs a command.

Exit codes: 0 every URL passed; 1 a URL failed and the rollback ran and succeeded (or platform_rollback: the host owns it); 3 the rollback
failed, timed out or could not start (loud stop: the bad deploy is still live); 2 the config is missing or invalid (fails closed, no URL is hit).

Side effects: up to `attempts` GETs per URL, `interval` seconds apart, redirects NOT followed (a 3xx is the status; it passes only if `expected_status` lists it); on a failure, one rollback subprocess. Prints one `PASS|FAIL|ROLLBACK ...` line per step.
"""
import argparse
import json
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request


def load(path):
    """Return the validated config dict, or raise ValueError (the caller exits 2)."""
    try:
        with open(path) as f:
            c = json.load(f)
    except (OSError, ValueError) as e:
        raise ValueError(f"config unreadable: {e}")
    if not isinstance(c, dict):
        raise ValueError("config must be a JSON object")
    urls = c.get("urls")
    if not isinstance(urls, list) or not urls:
        raise ValueError("urls must be a non-empty list")
    for u in urls:
        if not isinstance(u, str) or urllib.parse.urlsplit(u).scheme not in ("http", "https") or not urllib.parse.urlsplit(u).netloc:
            raise ValueError(f"url must be http(s): {u!r}")
    for k, d in (("timeout", 10), ("rollback_timeout", 600)):
        v = c.get(k, d)
        if isinstance(v, bool) or not isinstance(v, (int, float)) or v <= 0:
            raise ValueError(f"{k} must be a positive number")
    a = c.get("attempts", 3)
    if isinstance(a, bool) or not isinstance(a, int) or a < 1:
        raise ValueError("attempts must be a positive integer")
    i = c.get("interval", 5)
    if isinstance(i, bool) or not isinstance(i, (int, float)) or i < 0:
        raise ValueError("interval must be a number >= 0")
    es = c.get("expected_status")
    if es is not None and not (isinstance(es, list) and es and all(isinstance(s, int) and not isinstance(s, bool) for s in es)):
        raise ValueError("expected_status must be a non-empty list of ints")
    if not isinstance(c.get("platform_rollback", False), bool):
        raise ValueError("platform_rollback must be true or false")
    rb = c.get("rollback")
    if not c.get("platform_rollback"):
        if not (isinstance(rb, list) and rb and all(isinstance(a, str) and a for a in rb)):
            raise ValueError("rollback must be a non-empty argv list of strings (or set platform_rollback: true)")
    return c


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None  # a 3xx surfaces as HTTPError, so its code is the status


_OPENER = urllib.request.build_opener(_NoRedirect)


def probe(url, timeout, expected):
    """Return (ok, detail) for one GET."""
    try:
        with _OPENER.open(url, timeout=timeout) as r:
            code = r.status
    except urllib.error.HTTPError as e:
        code = e.code
    except Exception as e:  # URLError, timeout, reset: any failure to be served is a fail
        why = getattr(e, "reason", None)  # the class only: the words can quote a proxy or an address with its sign-in
        return False, (re.match(r"Tunnel connection failed: \d+", str(why)) or [type(why if isinstance(why, Exception) else e).__name__])[0]
    ok = code in expected if expected else 200 <= code < 300
    return ok, f"status {code}"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--config", required=True, help="JSON config file")
    try:
        c = load(ap.parse_args(argv).config)
    except ValueError as e:
        print(f"CONFIG-INVALID {e}", file=sys.stderr)
        return 2
    failed = False
    for u in c["urls"]:
        n = c.get("attempts", 3)
        for k in range(1, n + 1):
            ok, d = probe(u, c.get("timeout", 10), c.get("expected_status"))
            if ok:
                break
            if k < n:
                time.sleep(c.get("interval", 5))
        failed |= not ok
        print(f"PASS {u} {d} (attempt {k})" if ok else f"FAIL {u} {d} after {n} attempts")
    if not failed:
        return 0
    if c.get("platform_rollback"):
        print("PLATFORM-ROLLBACK verify-only: the host owns the rollback; nothing run")
        return 1
    try:
        p = subprocess.run(c["rollback"], capture_output=True, text=True, timeout=c.get("rollback_timeout", 600))
    except (OSError, subprocess.TimeoutExpired) as e:
        print(f"ROLLBACK-FAILED {type(e).__name__}: {e} -- bad deploy still live, stop")
        return 3
    if p.returncode:
        print(f"ROLLBACK-FAILED exit {p.returncode}: {p.stderr.strip()[:200]} -- bad deploy still live, stop")
        return 3
    print("ROLLBACK-OK rolled back after failed verify")
    return 1


if __name__ == "__main__":
    sys.exit(main())
