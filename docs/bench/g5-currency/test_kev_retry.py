#!/usr/bin/env python3
"""Self-test: snapshot.kev() retries the CISA KEV fetch 3x on IncompleteRead/OSError, then raises."""
import http.client, io, json, urllib.request, snapshot as S

def flaky(errs):
    calls = []
    def fake(req, timeout=None):
        calls.append(req.full_url)
        if len(calls) <= errs:
            raise http.client.IncompleteRead(b"x") if len(calls) % 2 else OSError("reset")
        return io.BytesIO(json.dumps({"catalogVersion": "v1", "vulnerabilities": [{"cveID": "CVE-1"}]}).encode())
    return fake, calls

def test():
    real = urllib.request.urlopen
    try:
        urllib.request.urlopen, calls = flaky(2)
        assert S.kev() == {"catalogVersion": "v1", "ids": ["CVE-1"]} and len(calls) == 3
        urllib.request.urlopen, calls = flaky(3)
        try:
            S.kev(); assert False, "should raise"
        except (http.client.IncompleteRead, OSError):
            assert len(calls) == 3
    finally:
        urllib.request.urlopen = real

if __name__ == "__main__":
    test(); print("ok")
