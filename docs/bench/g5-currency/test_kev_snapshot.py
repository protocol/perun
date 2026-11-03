#!/usr/bin/env python3
"""Self-test: scoring takes KEV ids from the snapshot and never fetches the KEV feed; no snapshot KEV -> not exercised."""
import run_and_score as R

def test():
    calls = []
    def fake(url, data=None):
        calls.append(url)
        assert "cisa.gov" not in url, "live KEV fetch at score time"
        if url.endswith("/querybatch"):
            return {"results": [{"vulns": [{"id": "GHSA-x"}]}, {}]}
        return {"id": "GHSA-x", "aliases": ["CVE-9"]}
    real = R.http
    try:
        R.http = fake
        truths = {"f": [{"name": "a", "ecosystem": "npm", "current": "1"}, {"name": "b", "ecosystem": "npm", "current": "1"}]}
        assert R.kev_expected(truths, ["CVE-9"]) == {("f", "a")}
        assert R.kev_expected(truths, ["CVE-1"]) == set()
        assert R.kev_expected(truths, None) is None and R.kev_expected(truths, []) is None
    finally:
        R.http = real

if __name__ == "__main__":
    test(); print("ok")
