#!/usr/bin/env python3
"""Cut and check a lane's hand-back patch against a base pinned at lane start.

  lane_patch.py base                      print `git rev-parse HEAD` (save it at lane start)
  lane_patch.py cut BASE > OUT            `git add -N` untracked files, then `git diff --binary BASE`
  lane_patch.py check PATCH BASE REF [--scope PATH ...]

Never diff against a remote ref that can move: the two-dot diff holds the
reverse of every commit that landed after the lane started. Write OUT outside
the worktree: inside it the shell creates OUT first and `cut` would add it.

`check` applies PATCH to a throwaway index holding BASE's tree (the real index
and worktree are untouched). A patch that does not apply to BASE is refused;
if it does apply to REF's tree the message names the moved-base cause. With
--scope, every path the patch changes (both rename sides) must sit under a
scope path. Runs from the repo root whatever the caller's cwd. BASE must be a
full commit sha (40 or 64 hex; a ref name can move) and REF must resolve to a
commit. Any git error, or an empty patch, refuses (exit 1). Side effect of
`cut`: intent-to-add entries in the index.
ponytail: a mode-only reversal is caught only if `git apply` rejects the old
mode; confirm file modes by eye if the base changed one.
"""
import argparse
import os
import re
import subprocess
import sys
import tempfile


def git(*a, env=None, inp=None):
    """Run git; return stdout as bytes (decode only for messages and path lists)."""
    return subprocess.run(["git", *a], check=True, capture_output=True, env=env, input=inp).stdout


def txt(b):
    return b.decode(errors="replace")


def sha(x):
    """Full commit sha only (40 or 64 hex): a ref name can move, which defeats the pin."""
    return bool(re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", x))


def check(patch_path, base, ref, scope=()):
    """Return a list of refusal reasons (empty = OK). Raises nothing: git errors refuse."""
    try:
        if not sha(base):
            return [f"BASE must be a full commit sha (40 or 64 hex), got {base!r}"]
        git("rev-parse", "--verify", "--quiet", base + "^{commit}")
        try:
            git("rev-parse", "--verify", "--quiet", ref + "^{commit}")
        except subprocess.CalledProcessError:
            return [f"REF does not resolve to a commit: {ref!r}"]
        patch = open(patch_path, "rb").read()
        with tempfile.TemporaryDirectory() as d:
            env = {**os.environ, "GIT_INDEX_FILE": os.path.join(d, "idx")}
            git("read-tree", base, env=env)
            try:
                subprocess.run(["git", "apply", "--cached", "-"], check=True, capture_output=True,
                               env=env, input=patch)
            except subprocess.CalledProcessError as e:
                why = f"does not apply to {base[:9]}: {e.stderr.decode(errors='replace').strip()}"
                env2 = {**os.environ, "GIT_INDEX_FILE": os.path.join(d, "idx2")}
                git("read-tree", ref, env=env2)
                if subprocess.run(["git", "apply", "--cached", "--check", "-"], capture_output=True,
                                  env=env2, input=patch).returncode == 0:
                    why += "; applies to REF: cut against a moved ref"
                return [why]
            names = git("diff-index", "--cached", "--name-only", "-z", "--no-renames", base, env=env)
            bad = [f for f in txt(names).split("\0") if f and scope
                   and not any(f == s or f.startswith(s.rstrip("/") + "/") for s in scope)]
            return [f"out of scope: {f}" for f in bad]
    except (OSError, subprocess.CalledProcessError) as e:
        return [f"git error: {txt(getattr(e, 'stderr', None) or b'') or e}"]


def main(argv):
    p = argparse.ArgumentParser(prog="lane_patch.py", description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("base")
    sub.add_parser("cut").add_argument("base")
    c = sub.add_parser("check")
    c.add_argument("patch"), c.add_argument("base"), c.add_argument("ref")
    c.add_argument("--scope", action="append", default=[])
    a = p.parse_args(argv)
    try:
        # git apply from a subdirectory ignores patched paths outside it (fail-open): run from the root
        if a.cmd == "check":
            a.patch = os.path.abspath(a.patch)
        os.chdir(txt(git("rev-parse", "--show-toplevel")).strip())
        if a.cmd == "base":
            print(txt(git("rev-parse", "HEAD")).strip())
        elif a.cmd == "cut":
            if not sha(a.base):
                print("LANE_PATCH REFUSE: BASE must be a full commit sha (40 or 64 hex)")
                return 1
            for f in git("ls-files", "-z", "--others", "--exclude-standard").split(b"\0"):
                if f:
                    git("add", "-N", "--", f)
            sys.stdout.buffer.write(git("diff", "--binary", a.base))
        else:
            probs = check(a.patch, a.base, a.ref, a.scope)
            for x in probs:
                print("LANE_PATCH REFUSE:", x)
            if not probs:
                print("LANE_PATCH OK")
            return 1 if probs else 0
    except subprocess.CalledProcessError as e:
        print("LANE_PATCH REFUSE: git error:", txt(e.stderr).strip())
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
