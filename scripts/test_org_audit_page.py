#!/usr/bin/env python3
"""Tests: org_audit_driver.py run again a month later into the same --out keeps the earlier page, and the page and the
result file name the scanned commit of the repository, not the local commit that strips its scanner configuration.
The second run reads the TSV of org_inventory.py as its repository list. Lint rows are counted neither on the page nor in the summary,
and a check that was switched off is not called failed. An empty repository names no commit, and a folder that a scanner made read-only is removed too.
A stub stands in for review_checks.sh; local file:// repository, no network, fictional names."""
import glob, json, os, subprocess, sys, tempfile

D = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".claude", "skills", "deep-code-review", "scripts", "org_audit_driver.py")
G = ["git", "-c", "user.name=Jane Smith", "-c", "user.email=jane@example.com"]


def sh(*c, **kw):
    return subprocess.run(c, capture_output=True, text=True, **kw)


def write(path, text):
    with open(path, "w") as f:
        f.write(text)


def main():
    with tempfile.TemporaryDirectory() as t:
        src, out = os.path.join(t, "src"), os.path.join(t, "out")
        sh("git", "init", "-q", src)
        write(os.path.join(src, ".gitleaks.toml"), "")
        sh(*G, "-C", src, "add", "-A")
        sh(*G, "-C", src, "commit", "-qm", "c0")
        sh("git", "clone", "-q", "--bare", src, os.path.join(t, "acme", "widgets.git"))
        head = sh("git", "-C", src, "rev-parse", "HEAD").stdout.strip()
        write(os.path.join(t, "rc.sh"), "echo '[]'\n")
        write(os.path.join(t, "repos.txt"), "acme/widgets\n")
        write(os.path.join(t, "inventory.tsv"), "org\trepo\tvisibility\nacme\twidgets\tprivate\n")

        def drive(repos, **env):
            return sh(sys.executable, D, "--repos", os.path.join(t, repos), "--out", out,
                      env=dict(os.environ, ORG_AUDIT_BASE_URL="file://" + t, ORG_AUDIT_REVIEW_CHECKS=os.path.join(t, "rc.sh"), **env))

        r = drive("repos.txt")
        assert r.returncode == 0, r.stdout + r.stderr
        for f in os.listdir(out):  # the first run was in January
            os.rename(os.path.join(out, f), os.path.join(out, f[:f.rindex("-")] + "-20260101" + os.path.splitext(f)[1]))
        off = {"rule": "not-checked", "file": "", "line": 0}
        write(os.path.join(t, "rows.json"), json.dumps([{"file": "a.py", "line": 1, "rule": "F401", "message": "unused", "tool": "ruff"},
            {"file": "b.sh", "line": 1, "rule": "SC2086", "message": "note: Double quote", "tool": "shellcheck"},
            dict(off, tool="dep-currency", message="offline: REVIEW_OFFLINE=1, lookups skipped"), dict(off, tool="osv-scanner", message="REVIEW_OSV not set; x")]))
        write(os.path.join(t, "rc.sh"), f"cat '{t}/rows.json'\n")
        r = drive("inventory.tsv")
        assert r.returncode == 0 and r.stdout.count("\nacme/widgets\tOK\t0\t") == 1, r.stdout + r.stderr
        pages = sorted(glob.glob(out + "/PAGE-*.md"))
        assert len(pages) == 2 and pages[0].endswith("PAGE-20260101.md"), pages
        page = open(pages[1]).read()
        assert f"| `acme/widgets` at `{head[:12]}` | checked partly | 0 | 0 | 0 | 0 | 0 | 2 |" in page, page
        assert "| `dep-currency` | 1 | online lookup switched off" in page and "| `osv-scanner` | 1 | off by default |" in page, page
        rows = json.load(open(max(glob.glob(out + "/acme__widgets-*.json"))))
        assert rows[-1]["scanned_commit"] == head, rows
        # somebody pushes right after the clone: the page names the commit that was scanned, not the newer one on the server
        write(os.path.join(t, "git"), f"""#!/bin/sh
PATH='{os.environ["PATH"]}'
git "$@" || exit
case " $* " in *" clone "*)
  git -c user.name=Jane -c user.email=jane@example.com -C '{src}' commit -q --allow-empty -m late
  git -C '{src}' push -q '{t}/acme/widgets.git' HEAD;; esac
""")
        os.chmod(os.path.join(t, "git"), 0o755)
        r = drive("repos.txt", PATH=t + os.pathsep + os.environ["PATH"])
        late = sh("git", "-C", os.path.join(t, "acme", "widgets.git"), "rev-parse", "HEAD").stdout.strip()
        assert late != head and f"`acme/widgets` at `{head[:12]}`" in open(pages[1]).read(), f"scanned {head}, pushed {late}: {open(pages[1]).read()}"
        sh("git", "init", "-q", "--bare", os.path.join(t, "acme", "empty.git"))
        write(os.path.join(t, "empty.txt"), "acme/empty\n")
        write(os.path.join(t, "rc.sh"), "mkdir -p \"$TMPDIR/ro\"; echo x >\"$TMPDIR/ro/f\"; chmod a-w \"$TMPDIR/ro\"; echo '[]'\n")
        os.mkdir(os.path.join(t, "tmp"))
        r = drive("empty.txt", TMPDIR=os.path.join(t, "tmp"))
        assert r.returncode == 0 and "| `acme/empty` at `unknown` |" in open(pages[1]).read(), r.stdout + r.stderr + open(pages[1]).read()
        assert not os.listdir(os.path.join(t, "tmp")), "a read-only folder stays in the temporary folder"
    print("ok - 9 checks")


main()
