#!/usr/bin/env python3
"""land_pr.py — land ONE PR: rebase once if it is only behind base, then squash-merge pinned to the head SHA.

  land_pr.py N [--repo OWNER/NAME] [--timeout S] [--wait S] [--interval S] [--remote R]

Run inside a clean checkout of the repo (git remote --remote, default `origin`, must be the repo; the checkout is restored after the rebase). Steps: `land_ready.reasons` judges the PR; if the ONLY blocker is
"behind base" (same-repo head branch), rebase the head onto the current base ONCE, push with --force-with-lease, then wait
(up to --wait s, default 1800) for the new head to be ready. Never loops on update-branch and never rebases a PR that is not behind.
Then `gh pr merge N --squash --match-head-commit <head sha> --author-email <noreply>`, the noreply address built from the
account API (`gh api user`: `<id>+<login>@users.noreply.github.com`). Fails closed (exit 1, no merge) when that address is
unknown, the PR is not ready, the rebase conflicts or the new head never turns ready. Side effects: one force-push when behind;
one merge. Exit 0 merged, 1 refused, 3 bad arguments.
"""
import argparse
import json
import os
import re
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gh_rest  # noqa: E402
import land_ready  # noqa: E402  (reasons: the one readiness judge)
import pr_state  # noqa: E402
import surface_check as sc  # noqa: E402


def noreply(timeout):
    """The account's noreply author address from the API, or None when id/login are not readable."""
    rc, out, _ = sc._gh(["gh", "api", "user"], timeout)
    try:
        u = json.loads(out)
        uid, login = int(u["id"]), str(u["login"])
    except (ValueError, KeyError, TypeError):
        return None
    return f"{uid}+{login}@users.noreply.github.com" if rc == 0 and login else None


def _git(*args, timeout=120):
    try:
        return subprocess.run(["git", *args], capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=timeout)
    except subprocess.TimeoutExpired:
        return subprocess.CompletedProcess(args, 124, "", "timeout")


def rebase_once(slug, num, timeout, remote, email):
    """Rebase PR `num`'s same-repo head branch onto its base and force-push (lease on the old head), committing as the noreply
    identity. The caller's checkout must be clean; its branch/HEAD is restored afterwards. Returns the new SHA or raises RuntimeError."""
    url = _git("remote", "get-url", remote).stdout.strip()
    if not re.search(rf"[/:]{re.escape(slug)}(\.git)?/?$", url):
        raise RuntimeError(f"remote {remote} ({url or 'unknown'}) is not {slug}")
    if _git("status", "--porcelain", "--untracked-files=no").stdout.strip():
        raise RuntimeError("working tree is dirty: commit or discard first")
    rc, out, err = sc._gh(["gh", "api", f"repos/{slug}/pulls/{num}"], timeout)
    try:
        pr = json.loads(out)
        ref, old, base = pr["head"]["ref"], pr["head"]["sha"], pr["base"]["ref"]
        same = pr["head"]["repo"]["full_name"] == slug
    except (ValueError, KeyError, TypeError):
        raise RuntimeError(f"cannot read PR #{num} head (rc {rc})")
    if not same:
        raise RuntimeError("head is on a fork: rebase by hand")
    br = _git("symbolic-ref", "-q", "--short", "HEAD").stdout.strip()
    orig = ["switch", br] if br else ["switch", "--detach", _git("rev-parse", "HEAD").stdout.strip()]
    try:
        for cmd in (("fetch", remote, base, ref), ("switch", "--detach", f"{remote}/{ref}")):
            if _git(*cmd).returncode:
                raise RuntimeError("git " + cmd[0] + " failed")
        ident = ["-c", f"user.name={email.split('+', 1)[1].split('@')[0]}", "-c", f"user.email={email}"]
        if _git(*ident, "rebase", f"{remote}/{base}").returncode:
            _git("rebase", "--abort")
            raise RuntimeError("rebase conflicts: resolve by hand")
        if _git("push", f"--force-with-lease={ref}:{old}", remote, f"HEAD:refs/heads/{ref}").returncode:
            raise RuntimeError("push refused (head moved?)")
        return _git("rev-parse", "HEAD").stdout.strip()
    finally:
        _git(*orig)


def land(slug, num, timeout, wait, interval, sleep, remote="origin"):
    """Land PR `num`; returns (exit code, message)."""
    email = noreply(timeout)
    if not email:
        return 1, "noreply author email unknown (gh api user): refusing to merge"
    try:
        sha = pr_state.read_pr(slug, num, timeout)["headRefOid"]
    except pr_state.ReadError as e:
        return 1, str(e)
    why = land_ready.reasons(slug, num, timeout, head=sha)
    if why and "behind base" in why and all(w == "behind base" or w.startswith("perun/review") for w in why):
        # ponytail: a behind PR's receipt (perun/review) is for the old head; it is re-judged after the rebase below
        try:
            sha = rebase_once(slug, num, timeout, remote, email)
        except RuntimeError as e:
            return 1, f"#{num} rebase failed: {e}"
        waited = 0.0
        while True:
            why = land_ready.reasons(slug, num, timeout, head=sha)
            if not why or waited >= wait:  # "head moved" keeps polling: right after our push GitHub may still report the old head
                break
            sleep(interval)
            waited += interval
    if why:
        return 1, f"#{num} not ready: " + "; ".join(why)
    rc, _, err = sc._gh(["gh", "pr", "merge", str(num), "--repo", slug, "--squash", "--match-head-commit", sha,
                         "--author-email", email], timeout)
    return (0, f"#{num} merged at {sha}") if rc == 0 else (1, f"#{num} merge failed (rc {rc}): {err.strip()[:200]}")


def main(argv):
    """CLI entry point; returns the exit code."""
    ap = argparse.ArgumentParser(prog="land_pr.py", description=__doc__.splitlines()[0])
    ap.add_argument("number", type=int)
    ap.add_argument("--repo", default="")
    ap.add_argument("--remote", default="origin")
    ap.add_argument("--timeout", type=float, default=60.0)
    ap.add_argument("--wait", type=float, default=1800.0)
    ap.add_argument("--interval", type=float, default=30.0)
    try:
        a = ap.parse_args(argv)
    except SystemExit as exc:
        return 3 if exc.code else 0
    slug = a.repo or gh_rest._slug() or ""
    if not sc.REPO_SLUG_RE.match(slug):
        print("land_pr: need OWNER/NAME", file=sys.stderr)
        return 3
    code, msg = land(slug, a.number, a.timeout, a.wait, a.interval, sc._sleep, a.remote)
    print(msg, file=sys.stdout if code == 0 else sys.stderr)
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
