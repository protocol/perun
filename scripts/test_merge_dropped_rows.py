#!/usr/bin/env python3
"""Tests: merge_findings.py reads the machine report's `review.scope` and lists every dropped row with its reason;
post_review.sh runs the verdict gate before posting (stub `gh`, fictional data, no network)."""
import json
import os
import subprocess
import sys
import tempfile

SK = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".claude", "skills", "deep-code-review", "scripts")
MERGE, VERDICT, POST = (os.path.join(SK, f) for f in ("merge_findings.py", "finding_verdict.py", "post_review.sh"))


def main():
    n = 0

    def check(cond, msg):
        nonlocal n
        n += 1
        if not cond:
            sys.exit(f"FAIL: {msg}")

    with tempfile.TemporaryDirectory() as t:
        with open(os.path.join(t, "a.py"), "w") as fh:
            fh.write("".join(f"line number {i}\n" for i in range(1, 101)))

        def row(i, line, sev="High", **kw):
            return {"id": i, "severity": sev, "title": f"title {i}", "evidence": [f"a.py:{line}"],
                    "snippet": f"line number {line}", "observation": "o", "fix": "f", **kw}

        def write(name, data):
            path = os.path.join(t, name)
            with open(path, "w") as fh:
                json.dump(data, fh)
            return path

        def merge(data, *extra):
            r = subprocess.run([sys.executable, MERGE, "--root", t, *extra, write("in.json", data)], capture_output=True, text=True)
            check(r.returncode == 0, f"merge failed: {r.stderr}")
            return json.loads(r.stdout)

        low = row("low", 50, confidence_score=30)
        for data in ({"review": {"scope": "FULL"}, "findings": [low]}, {"scope": "FILE", "findings": [low]}):
            out = merge(data)
            check([f["id"] for f in out["findings"]] == ["low"] and "dropped_rows" not in out, f"wide scope keeps it: {out}")
        check(merge({"review": {"scope": "DIFF"}, "findings": [low]})["findings"] == [], "nested DIFF still filters")

        rows = [row("m1", 10, "Low", mechanism="x"), row("m2", 12, "Medium", mechanism="x"), row("m3", 14, "Critical", mechanism="x"),
                row("cap", 80, "Low"), row("gone", 60, snippet="not in the file"), low,
                row("rej", 70, verdict="rejected", reject_reason="r"), row("bad", 90, verdict="confirmed")]
        for r_ in rows:
            if r_["id"] == "rej":
                del r_["severity"]
        out = merge({"findings": rows}, "--cap", "1")
        got = {r_["id"]: r_ for r_ in out.get("dropped_rows", [])}
        check([f["id"] for f in out["findings"]] == ["m3"], f"kept: {out}")
        check({i: r_["reason"] for i, r_ in got.items()} ==
              {"m1": "duplicate", "m2": "duplicate", "cap": "over_cap", "gone": "ungrounded", "low": "low_confidence",
               "rej": "rejected", "bad": "invalid_verdict"}, f"every dropped id with its reason: {got}")
        check(len(out["dropped_rows"]) == sum(out["dropped"].values()), f"rows match counts: {out['dropped']}")
        check(got["m1"].get("merged_into") == "m3" and got["m2"].get("merged_into") == "m3", f"merged_into names the survivor: {got}")
        check(got["gone"]["ground_reason"] and got["gone"]["evidence"] == ["a.py:60"], f"detail: {got['gone']}")

        r = subprocess.run([sys.executable, VERDICT, write("v.json", {"findings": [row(
            "c", 10, verdict="needs_validation", blockers=["b"], validation_plan="p", merged_into="m3") | {"severity": None}]})],
            capture_output=True, text=True)
        check("unknown field" not in r.stdout, f"merged_into is an allowed field: {r.stdout}")

        # posting: stub gh records any call
        log = os.path.join(t, "gh.log")
        os.makedirs(os.path.join(t, "bin"))
        with open(os.path.join(t, "bin", "gh"), "w") as fh:
            fh.write('#!/usr/bin/env bash\necho "$*" >>"$GH_LOG"; cat >"$GH_LOG.stdin"\n')
        os.chmod(os.path.join(t, "bin", "gh"), 0o755)
        with open(os.path.join(t, ".banlist.txt"), "w") as fh:
            fh.write("zzz-never-matches\n")
        env = dict(os.environ, PATH=os.path.join(t, "bin") + os.pathsep + os.environ["PATH"], GH_LOG=log,
                   BANLIST_DIR=t, GROUND_ROOT=t)

        def post(data):
            if os.path.exists(log):
                os.remove(log)
            r = subprocess.run(["bash", POST, "7", write("p.json", data), "--post"], capture_output=True, text=True, env=env, cwd=t)
            return r.returncode, r.stderr, os.path.exists(log)

        good = row("F1", 10)
        unrated = {k: v for k, v in row("F2", 20).items() if k != "severity"}
        refusals = [
            (unrated, "F2: unrated or incomplete row, no severity"),
            (row("F3", 20, severity=""), "F3: unrated"),
            ({k: v for k, v in row("F4", 20).items() if k != "title"}, "F4: unrated or incomplete row, no title"),
            (row("F5", 20, verdict="confirmed"), "F5: confirmed requires"),
            (dict(unrated, id="F6", verdict="needs_validation", blockers=["b"], validation_plan="p"), "F6: needs_validation rows are not posted"),
            (dict(unrated, id="F7", verdict="rejected", reject_reason="r"), "F7: rejected rows are not posted"),
            (row("F8", 20, polarity="Gap"), "F8: polarity must be gap or strength"),
            ({k: v for k, v in row("F9", 20).items() if k != "id"}, "None: unrated or incomplete row, no id"),
            (row("F10", 20, title=""), "F10: unrated or incomplete row, no title"),
            ("not a row", "None: row is not an object"),
            (row("F11", 20, title="   "), "F11: unrated or incomplete row, no title"),
            (row("F12", 20, id=12), "12: unrated or incomplete row, no id"),
            (row("F13", 20, id=["F13"]), "??F13??: unrated or incomplete row, no id"),
            # a newline in an id or a field name must not start a line of its own in the terminal
            (dict(unrated, id="F14\nX", verdict="confirmed", **{"bad\nkey": 1}), "F14?X: unknown field: bad?key"),
        ]
        for bad, want in refusals:
            code, err, called = post({"findings": [good, bad]})
            check(code == 1 and not called and want in err and "Traceback" not in err, f"{want}: {code} {called} {err}")
        code, err, called = post({"findings": [good], "dropped": {"over_cap": 1}, "dropped_rows": [{"id": "Z9", "title": "hidden-row-title"}]})
        with open(log + ".stdin") as fh:
            body = fh.read()
        check(code == 0 and called and "title F1" in body and "hidden-row-title" not in body, f"good file posts, dropped rows stay local: {code} {err}")
    print(f"Tests: {n}/{n}")


if __name__ == "__main__":
    main()
