#!/usr/bin/env python3
"""Tests: audit_sweep --recheck names, by fingerprint, which of two findings with the same tool, rule and file is gone, and stays
silent about single rows when their texts cannot tell them apart or something could hide one."""
import os, tempfile

from test_audit_recheck import check, commit, recheck, repo, row


def main():
    with tempfile.TemporaryDirectory() as t:
        p = repo(t)
        a, b = row(3, message="call one runs a shell"), row(9, message="call two runs a shell")
        rc, out, _ = recheck(t, p, [a, b], [dict(b, line=8)])
        lines = [x for x in out.splitlines() if x.startswith("  report line ")]
        check(rc == 1 and len(lines) == 2 and lines[0].startswith("  report line 3 (") and lines[0].endswith("): gone")
              and lines[1].startswith("  report line 9 (") and lines[1].endswith("): still there"), f"names the fixed one: {rc} {out}")
        rc, out, _ = recheck(t, p, [row(3), row(9)], [row(8)])
        check(out.count("cannot tell which of the rows that read the same") == 2 and "): gone" not in out, f"same text: {rc} {out}")
        rc, out, _ = recheck(t, p, [a, b], [row(8, message="reworded")])
        check("report line" not in out, f"a row that was not in the report: {rc} {out}")
        with open(os.path.join(p, "app.py"), "w") as fh:
            fh.write("x = 1  # nosec\n")
        commit(p)
        rc, out, _ = recheck(t, p, [a, b], [b])
        check("report line" not in out, f"a switch-off could hide the other: {rc} {out}")
    print("ok: 4 checks")


if __name__ == "__main__":
    main()
