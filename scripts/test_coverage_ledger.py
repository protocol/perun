#!/usr/bin/env python3
"""Tests for coverage_ledger.py (plain asserts; exits non-zero on failure)."""
import json, os, subprocess, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SD = os.path.join(ROOT, ".claude", "skills", "deep-code-review", "scripts")
sys.path.insert(0, SD)
import coverage_ledger as cl  # noqa: E402

assert cl.parse_domains("A-C,W") == ["A", "B", "C", "W"] and len(cl.parse_domains("A-T,W")) == 21
for bad in ("C-A", "a", "", "A-"):
    try:
        cl.parse_domains(bad)
        raise AssertionError(bad)
    except ValueError:
        pass

D = ["A", "B", "C"]
full = {"A": {"status": "scanned"}, "B": {"status": "not-applicable", "probe": "grep x", "fact": "0 matches"},
        "C": {"status": "scanned"}}
chk = lambda doc: cl.check(doc, D)
assert chk({"coverage": full}) == ([], False)
assert chk({}) == (["coverage map missing"], True)
e, inc = chk({"coverage": {k: v for k, v in full.items() if k != "C"}, "incomplete_reason": "x"})
assert e == ["C: no coverage row"] and inc
assert "B: not-applicable needs probe and fact" in chk({"coverage": {**full, "B": {"status": "not-applicable", "fact": "f"}}})[0]
assert "A: status must be one of ['scanned', 'partial', 'not-scanned', 'not-applicable']" in chk({"coverage": {**full, "A": {"status": "done"}}})[0]
# a declined/blocked domain needs a note, and an incomplete run needs a stated reason
part = {**full, "C": {"status": "not-scanned"}}
assert "C: not-scanned needs a note saying why" in chk({"coverage": part, "incomplete_reason": "r"})[0]
part["C"] = {"status": "partial", "note": "blocked: no creds"}
assert chk({"coverage": part}) == (["incomplete run needs incomplete_reason"], True)
assert chk({"coverage": part, "incomplete_reason": "creds blocked C"}) == ([], True)
assert chk({"coverage": part, "incomplete_reason": "  "})[0]
# fan-out units
u = lambda **kw: {"coverage": full, "units": [{"id": "u1", **kw}], "incomplete_reason": "r"}
assert chk(u(status="scanned", finder="f1", lead_read=True)) == ([], False)
assert chk(u(status="scanned", finder="f1", lead_read=False))[0] == ["unit u1: scanned needs finder and lead_read true"]
assert chk(u(status="stalled"))[0] == ["unit u1: stalled needs a note saying why"]
assert chk(u(status="stalled", note="finder never returned")) == ([], True)
assert chk({"coverage": full, "units": [{"id": "u1", "status": "stalled", "note": "n"}]})[0] == ["incomplete run needs incomplete_reason"]

for bad_units in ({"id": "u1"}, "x", 0, ""):
    assert chk({"coverage": full, "units": bad_units, "incomplete_reason": "r"})[0] == ["units must be a list"], bad_units

with tempfile.TemporaryDirectory() as d:
    p = os.path.join(d, "f.json")
    run = lambda *a: subprocess.run([sys.executable, os.path.join(SD, "coverage_ledger.py"), *a], capture_output=True, text=True)
    json.dump({"coverage": full}, open(p, "w"))
    assert run("--domains", "A-C", p).returncode == 0
    assert run("--domains", "A-D", p).returncode == 1
    assert run(p).returncode == 1, "default A-T,W demands every row"
    assert run("--domains", "Z-A", p).returncode == 2 and run().returncode == 2 and run(os.path.join(d, "x")).returncode == 2
# --scorecard mode: one seeded test per invariant, each in a fresh throwaway git repo (fictional data only)
GENV = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com", "GIT_COMMITTER_NAME": "t",
        "GIT_COMMITTER_EMAIL": "t@example.com", "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull}
today = __import__("datetime").date.today().isoformat()


def sc_repo(d, commits=1, init=True):
    """Make `d` a repo with `commits` empty commits; return their shas, oldest first (no repo when init is False)."""
    git = lambda *a: subprocess.run(["git", "-C", d, *a], capture_output=True, text=True, env=GENV, check=True).stdout.strip()
    if init:
        git("init", "-q")
        for i in range(commits):
            git("commit", "-q", "--allow-empty", "-m", f"c{i}")
        return git("rev-list", "--reverse", "HEAD").split()
    return []


def sc_row(sha, **kw):
    return {"id": "widget-bytes", "why": "Smaller widgets load faster.", "unit": "bytes", "instrument": "echo 3", "value": 3,
            "sha": sha, "date": today, "floor": 10, "target": 3, "direction": "lower",
            "floor_change": "2026-01-01 initial floor", **kw}


def sc_run(d, rows, *a, name="sc.json", env=None):
    p = os.path.join(d, name)
    json.dump({"version": 1, "rows": rows}, open(p, "w"))
    r = subprocess.run([sys.executable, os.path.join(SD, "coverage_ledger.py"), "--scorecard", p, *a],
                       capture_output=True, text=True, env={**GENV, "GIT_CEILING_DIRECTORIES": os.path.dirname(d), **(env or {})})
    return r.returncode, (json.loads(r.stdout) if r.stdout else None)


def sc_states(d, rows, *a):
    rc, out = sc_run(d, rows, *a)
    return rc, [x["state"] for x in out["rows"]], out


with tempfile.TemporaryDirectory() as tmp:
    def mk(n, commits=1):
        os.makedirs(os.path.join(tmp, n))
        return os.path.join(tmp, n), sc_repo(os.path.join(tmp, n), commits)

    # every row PASS -> ok, exit 0, verdict PASS
    d, (h,) = mk("pass")
    rc, st, out = sc_states(d, [sc_row(h), sc_row(h, id="other-gaps", value=0, floor=0, target=0)])
    assert rc == 0 and st == ["PASS", "PASS"] and out["ok"] and out["verdict"] == "PASS" and not out["incomplete"], out
    # schema errors exit 1
    for name, rows, msg in (
        ("missing", [{k: v for k, v in sc_row(h).items() if k != "unit"}], "unit must be a non-empty string"),
        ("dup", [sc_row(h), sc_row(h)], "duplicate id widget-bytes"),
        ("dir", [sc_row(h, direction="up")], "direction must be higher or lower"),
        ("order-lo", [sc_row(h, floor=2, target=3)], "lower needs floor >= target"),
        ("order-hi", [sc_row(h, direction="higher", floor=9, target=3)], "higher needs floor <= target"),
        ("undated", [sc_row(h, floor_change="because")], "floor_change must be"),
        ("empty", [], "rows must be a non-empty list"),
    ):
        rc, out = sc_run(d, rows)
        assert rc == 1 and any(msg in e for e in out["errors"]), (name, out)
    # null value -> UNMEASURED, incomplete, still exit 0
    rc, st, out = sc_states(d, [sc_row(None, value=None, date=None)])
    assert (rc, st, out["incomplete"], out["verdict"]) == (0, ["UNMEASURED"], True, "UNMEASURED"), out
    # a sha that is not an ancestor of HEAD is stale
    side = subprocess.run(["git", "-C", d, "commit-tree", "-m", "x", "HEAD^{tree}"], capture_output=True, text=True, env=GENV).stdout.strip()
    assert sc_states(d, [sc_row(side)])[:2] == (0, ["UNMEASURED"])
    # far (> --max-commits) AND old (> --max-days) is stale; far-but-recent and near-but-old are fresh
    d2, shas = mk("far", 4)
    old = "2020-01-01"
    assert sc_states(d2, [sc_row(shas[0], date=old)], "--max-commits", "2")[:2] == (0, ["UNMEASURED"])
    assert sc_states(d2, [sc_row(shas[0])], "--max-commits", "2")[:2] == (0, ["PASS"]), "recent date keeps it fresh"
    assert sc_states(d2, [sc_row(shas[-2], date=old)], "--max-commits", "2")[:2] == (0, ["PASS"]), "near commit keeps it fresh"
    # not a git repo -> fail closed (stale), not a crash
    d3 = os.path.join(tmp, "norepo"); os.makedirs(d3)
    assert sc_states(d3, [sc_row("a" * 40)])[:2] == (0, ["UNMEASURED"])
    # past the floor in both directions -> exit 1, even when stale
    for kw in (dict(direction="lower", value=11), dict(direction="higher", floor=10, target=20, value=9)):
        rc, st, out = sc_states(d, [sc_row(h, **kw)])
        assert rc == 1 and st == ["FAIL"] and out["verdict"] == "FAIL" and out["errors"], (kw, out)
    assert sc_states(d, [sc_row("b" * 40, value=11)])[:2] == (1, ["FAIL"]), "FAIL applies to stale rows"
    # between floor and target -> below target, still ok; at the floor is not past it
    assert sc_states(d, [sc_row(h, value=8)])[:2] == (0, ["below target"])
    assert sc_states(d, [sc_row(h, value=10)])[:2] == (0, ["below target"])
    assert sc_states(d, [sc_row(h, direction="higher", floor=2, target=9, value=5)])[:2] == (0, ["below target"])
    # mixed rows: verdict is the worst state
    MIX = dict(PASS={}, B={"value": 8}, U={"value": None, "sha": None, "date": None}, F={"value": 11})
    rows = lambda *s: [{**sc_row(h, id=f"r{i}"), **MIX[k]} for i, k in enumerate(s)]
    for combo, want in ((("PASS", "U"), "UNMEASURED"), (("PASS", "U", "B"), "below target"), (("B", "F", "U"), "FAIL")):
        assert sc_run(d, rows(*combo))[1]["verdict"] == want, combo
    # ratchet: compare the working copy against --base
    d4, (h4,) = mk("ratchet")
    sc_run(d4, [sc_row(h4)], name="card.json")
    subprocess.run(["git", "-C", d4, "add", "card.json"], check=True, env=GENV)
    subprocess.run(["git", "-C", d4, "commit", "-qm", "card"], check=True, env=GENV)
    ra = lambda **kw: sc_run(d4, [sc_row(h4, **kw)], "--base", "HEAD", name="card.json")
    rc, out = ra(floor=20)
    assert rc == 1 and any("widget-bytes: floor loosened" in e for e in out["errors"]), out
    assert ra(floor=20, floor_change="2026-02-02 relaxed for a one-off import")[0] == 0
    assert ra(floor=5)[0] == 0, "tightening is fine"
    assert ra(direction="higher", floor=1, target=3)[0] == 1, "direction change counts as loosening"
    assert ra(direction="higher", floor=1, target=3, floor_change="2026-02-02 flipped metric")[0] == 0
    # hole 1: new floor_change text with a date that does not advance is still loosening
    assert ra(floor=20, floor_change="2026-01-01 other words")[0] == 1, "same-date floor_change must not pass"
    # hole 2: target loosening is gated like floors (lower: target up)
    assert ra(target=5)[0] == 1, "target loosened without a newer floor_change"
    assert ra(target=5, floor_change="2026-02-02 target relaxed")[0] == 0
    assert ra(target=2)[0] == 0, "tightening target is fine"
    # hole 3: deleted row needs a changelog.d scorecard-row-drop marker
    rc, out = sc_run(d4, [sc_row(h4, id="other-row")], "--base", "HEAD", name="card.json")
    assert rc == 1 and any("widget-bytes: row dropped" in e for e in out["errors"]), out
    os.makedirs(os.path.join(d4, "changelog.d"))
    open(os.path.join(d4, "changelog.d", "x.md"), "w").write("### Fixed\n- scorecard-row-drop: widget-bytes retired metric\n")
    assert sc_run(d4, [sc_row(h4, id="other-row")], "--base", "HEAD", name="card.json")[0] == 0
    os.remove(os.path.join(d4, "changelog.d", "x.md"))
    assert sc_run(d4, [sc_row(h4)], "--base", "no-such-ref", name="card.json")[0] == 1
    assert sc_run(d4, [sc_row(h4)], "--base", "HEAD", name="new.json")[0] == 0, "file absent at base"
    # row-drop marker already at base is found from a scorecard in a subdirectory (pathspec is top-relative)
    d5, (h5,) = mk("ratchet-sub")
    os.makedirs(os.path.join(d5, ".perun")); os.makedirs(os.path.join(d5, "changelog.d"))
    open(os.path.join(d5, "changelog.d", "x.md"), "w").write("### Fixed\n- scorecard-row-drop: widget-bytes retired metric\n")
    sc_run(d5, [sc_row(h5)], name=".perun/card.json")
    subprocess.run(["git", "-C", d5, "add", "."], check=True, env=GENV)
    subprocess.run(["git", "-C", d5, "commit", "-qm", "card"], check=True, env=GENV)
    rc, out = sc_run(d5, [sc_row(h5, id="other-row")], "--base", "HEAD", name=".perun/card.json")
    assert rc == 1 and any("widget-bytes: row dropped" in e for e in out["errors"]), "marker already at base must not count"
    # a git error (rc other than 0/1) in the marker lookup fails closed
    real_git = cl._git
    cl._git = lambda d, *a: (128, "") if a[0] == "grep" else real_git(d, *a)
    try:
        errs = cl._ratchet([sc_row(h5, id="other-row")], os.path.join(d5, ".perun"), "HEAD", "card.json")
    finally:
        cl._git = real_git
    assert any("widget-bytes" in e for e in errs), errs
    # bad usage / unreadable -> 2
    run = lambda *a: subprocess.run([sys.executable, os.path.join(SD, "coverage_ledger.py"), *a], capture_output=True, text=True).returncode
    assert run("--scorecard") == 2 and run("--scorecard", os.path.join(tmp, "absent.json")) == 2
    assert run("--scorecard", os.path.join(d, "sc.json"), "--max-days", "x") == 2

# the repo's own scorecard validates (schema + ratchet against HEAD; staleness is a state, not an error)
rc = subprocess.run([sys.executable, os.path.join(SD, "coverage_ledger.py"), "--scorecard", os.path.join(ROOT, ".perun", "scorecard.json")],
                    capture_output=True, text=True)
assert rc.returncode == 0 and json.loads(rc.stdout)["ok"], rc.stdout
print("test_coverage_ledger: all passed")
