"""Self-test for agentic_arm.py: canned report + stub `claude` on PATH. No paid call, never touches set1. Run: python3 test_agentic_arm.py"""
import json, os, stat, subprocess, sys, tempfile
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import agentic_arm as A

REPORT = """# Security audit: demo
## Per-standard table
| Item | Status | Basis | Files | Negative |
|---|---|---|---|---|
| Missing authentication on admin export | fail | guided:x | app.py:12, lib/h.py:40-44 | |
| Outbound TLS verification disabled | fail | tool:t | app.py:30 | |
| Weird thing nobody maps | fail | guided:y | app.py:50 | |
| Rate limiting | pass | tool:t | app.py:5 | `limiter()` |
## Routes
- GET /export app.py:12
## NOT CHECKED
- cookie flags app.py:99: no runtime
## Notes
- **High** `app.py:60` SSRF in fetch_url
"""


def test_parse():
    rows, unm = A.parse_report(REPORT, "fx")
    key = {(r["file"], r["line"], r["class"]) for r in rows}
    assert ("app.py", 12, "missing_authn") in key and ("lib/h.py", 40, "missing_authn") in key
    assert ("app.py", 30, "tls_off") in key and ("app.py", 60, "ssrf") in key
    assert ("app.py", 12, "route_inventory") in key
    assert [(u["line"], u["class"]) for u in unm] == [(50, "unmapped")] and unm[0]["text"]
    assert not any(r["line"] in (5, 99) for r in rows) and all(r["fixture"] == "fx" for r in rows)


def stub(d, body, cost="0.4", util="0.1", exit_=0):
    ev = [{"type": "rate_limit_event", "rate_limit_info": {"unifiedWindows": {"5h": {"utilization": float(util)}}}} if util else None,
          {"type": "result", "result": body, "total_cost_usd": float(cost), "is_error": False}]
    p = Path(d) / "claude"
    p.write_text("#!/bin/sh\ncat >/dev/null\necho '%s' >> \"$STUB_LOG\"\ncat <<'EOF2'\n%s\nEOF2\nexit %d\n" % (
        "call", "\n".join(json.dumps(e) for e in ev if e), exit_))
    p.chmod(p.stat().st_mode | stat.S_IEXEC)


def fixtures(d, n=3):
    for i in range(n):
        r = Path(d, "fx%d" % i)
        (r / ".git").mkdir(parents=True)


def go(body="x", cap=8.0, **kw):
    tmp = tempfile.mkdtemp()
    bd = Path(tmp, "bin"); bd.mkdir()
    stub(bd, body, **kw)
    fixtures(Path(tmp, "fx"))
    os.environ.update(PATH=str(bd) + os.pathsep + os.environ["PATH"], STUB_LOG=str(Path(tmp, "log")))
    rows, unm, errs = A.run(tmp, Path(tmp, "out"), Path(tmp, "fx"), cap)
    return Path(tmp), rows, unm, errs


def test_ok_and_scorer_accepts():
    tmp, rows, unm, errs = go(REPORT)
    assert not errs and len(Path(tmp, "log").read_text().split()) == 3
    import run_and_score as R
    assert len(R.load_rows(tmp / "out" / "rows.json")) == len(rows) == 3 * 5
    assert json.load(open(tmp / "out" / "meta.json"))["model"] == "claude-sonnet-5-5"


def test_cap_stops_loud():
    tmp, rows, unm, errs = go(REPORT, cap=1.0, cost="0.9")
    assert any("cap" in e.get("stop", "") for e in errs) and len(Path(tmp, "log").read_text().split()) < 3
    assert json.load(open(tmp / "out" / "errors.json"))["complete"] is False


def test_quota_and_missing_reading_and_empty():
    assert any("quota" in e.get("stop", "") for e in go(REPORT, util="0.85")[3])
    assert any("fail closed" in e.get("stop", "") for e in go(REPORT, util="")[3])
    assert any(e.get("error") == "empty report" for e in go("  ")[3])


if __name__ == "__main__":
    n = 0
    for k, f in list(globals().items()):
        if k.startswith("test_"):
            f(); n += 1
    print("Tests: %d/%d" % (n, n))
