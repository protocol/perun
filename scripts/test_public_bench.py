#!/usr/bin/env python3
"""scripts/public_bench.py on a made-up corpus of 8 cases, counted by hand. A fake check tool stands in: no scanner, no network."""
import contextlib, io, json, subprocess, sys, tempfile
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import public_bench as pb


def row(n, tool, rule, cwe=None, **more):
    msg = f"made up [CWE-{cwe}, HIGH]" if cwe else "made up"
    return {"file": f"testcode/T{n}.py", "line": 3, "tool": tool, "rule": rule, "message": msg, "text": msg, **more}


# T1-T4 are CWE-89 (T1, T2, T3 real), T5-T8 are CWE-79 (T5, T6 real): 5 real of 8.
TRUTH = "# name, category, real, cwe\n" + "".join(
    f"T{n},x,{str(n in (1, 2, 3, 5, 6)).lower()},{89 if n < 5 else 79}\n" for n in range(1, 9))
ROWS = [
    row(1, "semgrep", "sql", 89, tier="corroborated"), row(1, "bandit", "B608", 89, tier="corroborated"),
    row(2, "bandit", "B608", 89), row(4, "bandit", "B608", 89),
    row(5, "semgrep", "xss", 79, also=[{"tool": "bandit", "rule": "B703"}]),
    row(7, "semgrep", "xss", 79), row(8, "semgrep", "xss", 79), row(8, "semgrep", "xss", 79),
    row(2, "ruff-security", "S608"),  # no CWE of its own: bandit's B608
    row(3, "bandit", "B101", 703),  # another class: T3 stays missed
    {**row(3, "bandit", "B608", 89), "message": "lead: made up [CWE-89, HIGH]"},  # a lead: T3 stays missed, counted apart
    {**row(1, "semgrep", "xss", 89), "message": "lead: made up [CWE-89, HIGH]"},  # T1 has a finding too: not lead-only
    {"file": "helpers/a.py", "line": 1, "tool": "bandit", "rule": "B101", "message": "m", "text": "m"},
    {"file": "", "line": 0, "tool": "not-checked", "rule": "codeql", "message": f"codeql not run, see {Path.home()}/x and BenchmarkTest00001", "text": "m"},
]


def want(right, wrong, missed, precision):
    return {"right": right, "wrong": wrong, "missed": missed, "precision": precision}


def main():
    with tempfile.TemporaryDirectory() as t:
        t = Path(t)
        src = t / "src"
        (src / "testcode").mkdir(parents=True)
        (src / "truth.csv").write_text(TRUTH)
        (src / "testcode/T1.py").write_text("pass\n")
        g = ["git", "-C", str(src), "-c", "user.name=b", "-c", "user.email=b@example.com"]
        for a in (["init", "-q"], ["add", "-A"], ["commit", "-qm", "made up"]):
            subprocess.run(g + a, check=True, capture_output=True)
        head = subprocess.run(g + ["rev-parse", "HEAD"], check=True, capture_output=True, text=True).stdout.strip()
        pb.CORPORA["tiny"] = {"url": str(src), "commit": head, "licence": "none", "truth": "truth.csv", "format": "x"}
        pb.HUB = t / "hub.sh"
        (t / "rows").write_text(json.dumps(ROWS))
        pb.HUB.write_text(f'[ "$REVIEW_OFFLINE" = 1 ] && cat "{t / "rows"}" && echo "review_checks: 1 findings; analyzers ran: semgrep, bandit; skipped (not installed): x" >&2\n')
        pb.version = lambda tool: "not installed" if tool == "codeql" else "1.0"
        corpus = t / "got" / "tiny"
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            pb.main(["fetch", "tiny", "--into", str(t / "got")])
            for o in ("a", "b"):
                pb.main(["run", "tiny", "--dir", str(corpus), "--out", str(t / o)])
                pb.main(["score", "tiny", "--dir", str(corpus), "--out", str(t / o), "--pages", str(t / "pages")])
            assert pb.main(["check", str(t / "a"), str(t / "b")]) == 0
        n = json.loads((t / "a/result.json").read_text())["numbers"]
        # flagged in the right class: T1 T2 T5 (real), T4 T7 T8 (safe); missed: T3 T6
        assert n["overall"] == want(3, 3, 2, 0.5), n["overall"]
        assert n["tiers"] == {"corroborated": want(1, 0, 4, 1.0), "single": want(2, 3, 3, 0.4)}, n["tiers"]
        assert n["per_cwe"]["89"] == {"cases": 4, "real": 3, **want(2, 1, 1, 0.667)}, n["per_cwe"]
        assert n["per_cwe"]["79"] == {"cases": 4, "real": 2, **want(1, 2, 1, 0.333)}, n["per_cwe"]
        r = {k: (v["right"], v["wrong"], v["missed"]) for k, v in n["per_rule"].items()}
        assert r == {"bandit:B608": (2, 1, 1), "bandit:B703": (1, 0, 1), "ruff-security:S608": (1, 0, 2),
                     "semgrep:sql": (1, 0, 2), "semgrep:xss": (1, 2, 1)}, r
        assert n["lead_only"] == {"right": 1, "wrong": 0}, n["lead_only"]
        assert n["other_class_cases_per_rule"] == {"bandit:B101": 1}, n["other_class_cases_per_rule"]
        assert n["rows_outside_test_cases"] == 1 and n["not_checked"] == ["codeql not run, see ~/x and <case>"], n
        page = (t / "pages/tiny.md").read_text()
        assert "reports as ran: semgrep, bandit\n" in page, page
        assert "Not installed: codeql." in page and "T1" not in page and head in page, page
        assert "T1" not in (t / "pages/tiny.json").read_text()
        other = json.loads((t / "b/result.json").read_text())
        other["numbers"]["overall"]["right"] += 1
        (t / "b/result.json").write_text(json.dumps(other))
        with contextlib.redirect_stdout(out):
            assert pb.main(["check", str(t / "a"), str(t / "b")]) == 1
        for ran, gone in (("bandit", "semgrep"), ("semgrep(errors), bandit", "semgrep"), ("semgrep(bundled-only)", "semgrep")):
            meta = json.loads((t / "a/meta.json").read_text())
            (t / "a/meta.json").write_text(json.dumps({**meta, "analyzers_ran": ran}))
            try:
                pb.main(["score", "tiny", "--dir", str(corpus), "--out", str(t / "a"), "--pages", str(t / "none")])
            except SystemExit as e:
                assert f"nothing written: {gone} did not run" in str(e), e
            else:
                raise AssertionError(f"scored with {ran}")
            assert not (t / "none").exists()
        (corpus / "extra.py").write_text("pass\n")  # a changed corpus is refused
        try:
            pb.main(["score", "tiny", "--dir", str(corpus), "--out", str(t / "a")])
        except SystemExit as e:
            assert "differs from the pinned commit" in str(e), e
        else:
            raise AssertionError("a changed corpus was scored")
    print("test_public_bench: ok")


if __name__ == "__main__":
    main()
