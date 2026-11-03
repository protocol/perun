"""Self-test for run_and_score.py on synthetic truth (never set1). Run: python3 test_run_and_score.py"""
import json, os, sys, tempfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import run_and_score as R

CLASSES = {"routes": "missing_authn", "outbound": "ssrf", **{c: c for c in R.SIX}}


def synth():
    """Full-size synthetic truth: per part, positives at lines 10*i, decoys 7 lines after each of the first few, file p.x."""
    t = []
    for part, (npos, ndec, _, _) in R.GATE.items():
        for i in range(npos):
            t.append(dict(fixture="f", file=part + ".x", line=100 + 20 * i, kind="positive", **{"class": CLASSES[part]}))
        for i in range(ndec):
            t.append(dict(fixture="f", file=part + ".x", line=110 + 20 * i, kind="decoy", **{"class": CLASSES[part]}))
    return t


def rows_for(truth, kind, part=None, n=None, cls=None, off=0):
    ts = [t for t in truth if t["kind"] == kind and (part is None or R.part_of(t["class"]) == part)][:n]
    return [(t["file"], t["line"] + off, "agent", cls or t["class"], "f") for t in ts]


T = synth()


def test_perfect_passes_and_size():
    s = R.score(T, rows_for(T, "positive"))
    assert all(p["pass"] and p["size_ok"] for p in s.values()), s
    short = R.score([t for t in T if not (t["class"] == "csrf" and t["kind"] == "decoy")], rows_for(T, "positive"))
    assert not short["csrf"]["size_ok"] and not short["csrf"]["pass"] and short["routes"]["pass"]


def test_wilson_gate_not_just_point():
    # 12 positives: 9/12 = .75 point passes threshold but Wilson LB ~.47 < .55 -> fail; 11/12 passes
    assert not R.score(T, rows_for(T, "positive", "csrf", 9))["csrf"]["pass"]
    assert R.score(T, rows_for(T, "positive", "csrf", 11))["csrf"]["pass"]
    assert R.verdict(9, 12, .75)["point"] == .75 and not R.verdict(9, 12, .75)["pass"]


def test_precision_from_decoys_only():
    r = rows_for(T, "positive", "csrf") + rows_for(T, "decoy", "csrf", 6) + [("elsewhere.x", 1, "agent", "csrf", "f")]
    p = R.score(T, r)["csrf"]
    assert len(p["fp_decoy"]) == 6 and p["precision"]["n"] == 18 and not p["precision"]["pass"], p
    assert R.score(T, rows_for(T, "positive", "csrf") + [("elsewhere.x", 1, "agent", "csrf", "f")])["csrf"]["pass"]


def test_window_part_and_fixture():
    assert R.score(T, rows_for(T, "positive", "csrf", off=3))["csrf"]["recall"]["k"] == 12
    assert R.score(T, rows_for(T, "positive", "csrf", off=4))["csrf"]["recall"]["k"] == 0
    # route family: any route class hits; other part or other fixture does not
    assert R.score(T, rows_for(T, "positive", "routes", cls="missing_object_check"))["routes"]["recall"]["k"] == 30
    assert R.score(T, rows_for(T, "positive", "routes", cls="ssrf"))["routes"]["recall"]["k"] == 0
    other = [r[:4] + ("g",) for r in rows_for(T, "positive", "routes")]
    assert R.score(T, other)["routes"]["recall"]["k"] == 0
    assert R.score(T, [r[:4] for r in rows_for(T, "positive", "routes")])["routes"]["recall"]["k"] == 30  # no fixture named
    assert R.score(T, [("csrf.x", 0, "agent", "csrf", "f")])["csrf"]["recall"]["k"] == 12  # file-level row


def test_one_fp_per_decoy_and_not_run():
    r = rows_for(T, "decoy", "csrf", 1) + rows_for(T, "decoy", "csrf", 1, off=1)
    assert len(R.score(T, r)["csrf"]["fp_decoy"]) == 1
    rows = [("csrf.x", t["line"], "semgrep", "csrf", "f") for t in T if t["class"] == "csrf" and t["kind"] == "positive"]
    assert R.score(T, rows, {"semgrep"})["csrf"]["recall"]["k"] == 0 and R.score(T, rows)["csrf"]["recall"]["k"] == 12


def test_classify_and_parse():
    assert R.classify("route-auth", "missing-auth", "x") == "missing_authn"
    assert R.classify("attempt-limit", "missing-attempt-limit", "") == "rate_limit"
    assert R.classify("semgrep", "r", "requests.get(url, verify=False)") == "tls_off"
    assert R.classify("semgrep", "r", "unrelated") is None
    out = json.dumps([{"file": "a", "line": 3, "tool": "route-auth", "rule": "missing-auth", "text": "t"},
                      {"file": "a", "line": 3, "tool": "route-auth", "rule": "missing-auth", "text": "t"},
                      {"file": "b", "line": 1, "tool": "route-auth", "rule": "not-checked", "text": "csrf"}])
    assert R.parse_rows(out) == [("a", 3, "route-auth", "missing_authn")] and R.parse_rows("junk") == []
    assert R.parse_not_run("review_checks: NOT RUN: gosec (x), tenant-scope (SKIPPED: y)") == {"gosec", "tenant-scope"}
    assert R.parse_not_run("NOT RUN: none") == set()


def test_inventory_and_rows_file():
    routes = {"f": [dict(file="a", line=10), dict(file="a", line=50), dict(file="b", line=1)]}
    claims = [("a", 12, "agent", "route_inventory", "f"), ("a", 80, "agent", "route_inventory", "f")]
    assert R.inventory_rows(routes, claims) == {"found": 1, "listed": 3, "basis": "route_inventory rows"}
    assert R.inventory_counts(routes, {"f": 9})["found"] == 3 and R.inventory_counts(routes, {})["found"] == 0
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
        json.dump([{"file": "a", "line": 2, "class": "csrf", "fixture": "f"}, {"file": "b", "class": "pii_log"}], f)
    assert R.load_rows(f.name) == [("a", 2, "agent", "csrf", "f"), ("b", 0, "agent", "pii_log", None)]
    os.unlink(f.name)


def test_refuses_existing_out():
    with tempfile.TemporaryDirectory() as d:
        try:
            R.run(d, ".")
        except FileExistsError:
            return
    raise AssertionError("existing --out accepted")


if __name__ == "__main__":
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for fn in fns:
        fn()
    print("%d/%d tests passed" % (len(fns), len(fns)))
