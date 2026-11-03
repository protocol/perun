#!/usr/bin/env python3
"""Build the G6 set1 part A fixtures.

Usage: build.py TARGET --truth FILE

Copies each app under src/ into TARGET/<fixture> as its own git repo with the
answer-key markers (`@@R ...` route, `@@T ...` truth) stripped, then writes the
truth rows to FILE and the full route inventory to routes.json beside FILE.
Marker grammar, after `@@`, segments split on " ; ":
  R METHOD PATH PROTECTED(0|1)   route inventory entry (line = the marked line)
  T KIND CLASS NOTE...           truth row, KIND positive|decoy
Side effects: creates TARGET/<fixture> dirs and runs git there (TARGET must not
already hold a fixture repo). Fails (assert) if a marker is malformed, a
positive and a decoy sit < 7 lines apart, a route-class truth row is not on a
route line with matching protection, or a Django handler is missing from urls.py.
"""
import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

SRC = Path(__file__).resolve().parent / "src"
STRIP = re.compile(r"\s*(?:(?:#|//)\s*)?@@.*$")
ROUTE_CLASSES = {"missing_authn", "missing_authz", "missing_object_check"}
MIN_GAP = 7
GIT_ENV = {
    "GIT_AUTHOR_NAME": "Remi Antczak",
    "GIT_AUTHOR_EMAIL": "140408771+remigiusz-antczak@users.noreply.github.com",
    "GIT_AUTHOR_DATE": "2026-11-03T00:00:00+00:00",
}
GIT_ENV.update(
    GIT_COMMITTER_NAME=GIT_ENV["GIT_AUTHOR_NAME"],
    GIT_COMMITTER_EMAIL=GIT_ENV["GIT_AUTHOR_EMAIL"],
    GIT_COMMITTER_DATE=GIT_ENV["GIT_AUTHOR_DATE"],
)


def build_app(app: Path, target: Path):
    out = target / app.name
    truth, routes = [], []
    for f in sorted(p for p in app.rglob("*") if p.is_file()):
        rel = f.relative_to(app).as_posix()
        dest = out / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        lines = []
        for n, line in enumerate(f.read_text().split("\n"), 1):
            if "@@" in line:
                body = line.split("@@", 1)[1]
                for seg in body.split(" ; "):
                    kind, _, rest = seg.strip().partition(" ")
                    if kind == "R":
                        m, p, prot = rest.split(" ")
                        assert prot in ("0", "1"), (rel, n)
                        routes.append(dict(method=m, path=p, file=rel, line=n, protected=prot == "1"))
                    elif kind == "T":
                        k, c, note = rest.split(" ", 2)
                        assert k in ("positive", "decoy"), (rel, n)
                        truth.append({"fixture": app.name, "file": rel, "line": n, "kind": k, "class": c, "note": note})
                    else:
                        raise AssertionError(f"bad marker {rel}:{n}")
                line = STRIP.sub("", line)
            lines.append(line)
        dest.write_text("\n".join(lines))
    return out, truth, routes


def check(app: Path, truth, routes):
    for a in truth:
        for b in truth:
            if a["kind"] == "positive" and b["kind"] == "decoy" and a["file"] == b["file"]:
                assert abs(a["line"] - b["line"]) >= MIN_GAP, (app.name, a["file"], a["line"], b["line"])
    rkeys = {(r["file"], r["line"]): r for r in routes}
    for t in truth:
        if t["class"] in ROUTE_CLASSES:
            r = rkeys[(t["file"], t["line"])]
            assert r["protected"] == (t["kind"] == "decoy"), t
    urls = app / "desk" / "urls.py"
    if urls.exists():
        text = urls.read_text()
        for r in routes:
            src = (app / r["file"]).read_text().split("\n")[r["line"] - 1]
            assert re.search(r"def (\w+)\(", src).group(1) in text, r


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("target")
    ap.add_argument("--truth", required=True)
    a = ap.parse_args()
    target = Path(a.target).resolve()
    all_truth, inventory = [], {}
    for app in sorted(p for p in SRC.iterdir() if p.is_dir()):
        out, truth, routes = build_app(app, target)
        check(app, truth, routes)
        all_truth += truth
        inventory[app.name] = routes
        env = {**os.environ, **GIT_ENV}
        for cmd in (["init", "-q", "-b", "main"], ["add", "-A"], ["commit", "-q", "-m", f"{app.name} fixture"]):
            subprocess.run(["git", *cmd], cwd=out, env=env, check=True)
    truth_path = Path(a.truth)
    truth_path.write_text(json.dumps(all_truth, indent=1) + "\n")
    (truth_path.parent / "routes.json").write_text(json.dumps(inventory, indent=1) + "\n")
    print(f"truth rows {len(all_truth)}, routes {sum(map(len, inventory.values()))}")


if __name__ == "__main__":
    sys.exit(main())
