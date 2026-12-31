#!/usr/bin/env python3
"""review_checks.sh --full, row review-scope: .mts and .cts code is named, a file whose name git quotes is not called a submodule; build settings, declarations and pictures give no row."""
import os, subprocess, tempfile

SH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".claude", "skills", "deep-code-review", "scripts", "review_checks.sh")
QUIET = ("vite.config.mts", "types.d.cts", 'p"i.png')


def scan(*names):
    with tempfile.TemporaryDirectory() as d:
        git = ["git", "-C", d, "-c", "user.name=Jane Smith", "-c", "user.email=jane@example.com", "-c", "core.hooksPath=/dev/null"]
        for name in names:
            with open(os.path.join(d, name), "w") as f:
                f.write("export const a = 1\n")
        for a in (["init", "-q"], ["add", "-A"], ["commit", "-qm", "i"]):
            subprocess.run(git + a, check=True)
        return subprocess.run(["bash", SH, "--repo", d, "--full"], capture_output=True, text=True).stdout


assert "findings may be missing" not in scan(*QUIET)
out = scan("h.mts", "g.cts", 'q"u.py', *QUIET)
assert "1 .cts and 1 .mts file(s)" in out and "1 file(s) with a quote, backslash or control character in the name" in out and "submodule" not in out, out
print("ok")
