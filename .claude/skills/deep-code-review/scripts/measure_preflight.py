#!/usr/bin/env python3
"""Preflight before a measurement run outside a fresh gated worktree.

Usage: measure_preflight.py [--root DIR] [--dev-types DIR]... (repeat the flag once per dir).
       measure_preflight.py --check-rows FILE   (audit-row gate, see below).  Exits 1 when DIR/node_modules/.package-lock.json
differs from DIR/package-lock.json in the node_modules/ package entries (version or integrity; link entries skipped;
a missing installed entry is exempt only if the committed one is optional, devOptional or peer; an installed entry
not committed counts), when either lockfile is unreadable or has no "packages" key (fail closed), or when a given
generated dev-types dir (relative to root) exists. Prints each difference, then PASS, or FAIL plus the line
`scope-limit: measured without a passing preflight`. Read-only.
Also prints one WARNING (exit code unchanged) when `node --version` has another major than the release image (last
`FROM node:N` of DIR/Dockerfile) or DIR/.nvmrc. No pin, a non-numeric pin or no local node: silent.

--check-rows FILE: every line starting `measurement:` is a row and must carry `preflight: PASS` or the exact
line `scope-limit: measured without a passing preflight`; exits 1 naming each row with neither (a `preflight: FAIL`
row counts), 2 when FILE is unreadable. A file with no row passes. Row format: references/parallel-audit.md.
"""
import argparse
import json
import os
import re
import subprocess
import sys

PFX = "node_modules/"
SCOPE = "scope-limit: measured without a passing preflight"


def pkgs(path):
    with open(path) as f:
        p = json.load(f)["packages"]
    return {k: v for k, v in p.items() if k.startswith(PFX)}


def node_warnings(root):
    """One line per pin file (Dockerfile, .nvmrc) whose Node major differs from the local `node --version`."""
    pins = []
    for name, rx in (("Dockerfile", r"(?im)^FROM\s+(?:--\S+\s+)*(?:\S+/)?node:(\d+)"), (".nvmrc", r"\A\s*v?(\d+)")):
        try:
            with open(os.path.join(root, name), encoding="utf-8", errors="replace") as f:
                found = re.findall(rx, f.read())
        except OSError:
            continue
        if found:
            pins.append((name, found[-1]))
    if not pins:
        return []
    try:
        local = re.match(r"v(\d+)", subprocess.run(["node", "--version"], capture_output=True, text=True, timeout=10).stdout)
    except (OSError, subprocess.SubprocessError):
        return []
    return [f"WARNING: local Node {local[1]} differs from Node {v} in {name}" for name, v in pins if local and v != local[1]]


def check_rows(path):
    try:
        lines = open(path, encoding="utf-8").read().splitlines()
    except OSError as e:
        print(f"cannot read rows file: {e!r}")
        return 2
    bad = [f"line {n}: {ln.strip()}" for n, ln in enumerate(lines, 1)
           if ln.lstrip().startswith("measurement:") and "preflight: PASS" not in ln and SCOPE not in ln]
    for b in bad:
        print(b)
    print("FAIL" if bad else "PASS")
    return 1 if bad else 0


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=".")
    ap.add_argument("--dev-types", action="append", default=[])
    ap.add_argument("--check-rows")
    a = ap.parse_args(argv)
    if a.check_rows:
        return check_rows(a.check_rows)
    bad = []
    try:
        want = pkgs(os.path.join(a.root, "package-lock.json"))
        have = pkgs(os.path.join(a.root, "node_modules", ".package-lock.json"))
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
        print(f"FAIL: cannot read lockfile snapshot: {e!r}")
        print("scope-limit: measured without a passing preflight")
        return 1
    for k, w in want.items():
        if w.get("link"):
            continue
        h = have.get(k)
        if h is None:
            if not (w.get("optional") or w.get("devOptional") or w.get("peer")):
                bad.append(f"missing installed: {k}")
        elif (h.get("version"), h.get("integrity")) != (w.get("version"), w.get("integrity")):
            bad.append(f"differs: {k} installed {h.get('version')} committed {w.get('version')} (integrity may differ)")
    bad += [f"installed but not committed: {k}" for k in have if k not in want and not have[k].get("link")]
    bad += [f"dev-types dir exists: {d}" for d in a.dev_types if os.path.exists(os.path.join(a.root, d))]
    for b in bad + node_warnings(a.root):
        print(b)
    print("FAIL" if bad else "PASS")
    if bad:
        print("scope-limit: measured without a passing preflight")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
