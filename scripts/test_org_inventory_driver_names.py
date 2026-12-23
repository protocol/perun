#!/usr/bin/env python3
"""Tests: org_inventory.py --results-dir reads what org_audit_driver.py really writes. The real driver scans local
file:// repos with a stub review_checks.sh, then the inventory (fake in-process API, no network, fictional acme-org
data) counts them: `app` and `app.x` do not mix, a `[]` file or a one-byte log without a summary row does not count,
PARTIAL, FAILED, stale and broken results are not covered, and the four totals add up to the repo count."""
import datetime
import json
import os
import re
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import test_org_inventory as ti  # noqa: E402  (reuses its in-process runner and fake response)

DRIVER = os.path.join(os.path.dirname(ti.S), "org_audit_driver.py")
NAMES = ["web", "app", "app.x", "empty", "log", "part", "broke", "nofile"]
DAY = datetime.date.today().strftime("%Y%m%d")
G = ["git", "-c", "user.name=Jane Smith", "-c", "user.email=jane@example.com"]


def fake_open(req, timeout=None):
    if "/repos" not in req.full_url:
        return ti.resp({"public_repos": len(NAMES)})
    return ti.resp([{"name": n, "visibility": "public"} for n in NAMES])


def write(path, text):
    with open(path, "w") as fh:
        fh.write(text)


def main():
    n = 0

    def check(cond, msg):
        nonlocal n
        n += 1
        if not cond:
            sys.exit(f"FAIL: {msg}")

    ti.fake_open = fake_open
    with tempfile.TemporaryDirectory() as t:
        res, inv, src = os.path.join(t, "res"), os.path.join(t, "inv"), os.path.join(t, "src")
        subprocess.run(["git", "init", "-q", src], check=True)
        write(os.path.join(src, "a.txt"), "x")
        subprocess.run([*G, "-C", src, "add", "-A"], check=True)
        subprocess.run([*G, "-C", src, "commit", "-qm", "c0"], check=True)
        for name in ("web", "app.x"):
            subprocess.run(["git", "clone", "-q", "--bare", src, os.path.join(t, "acme-org", name + ".git")], check=True)
        write(os.path.join(t, "rc.sh"), "#!/usr/bin/env bash\necho '[]'\n")
        write(os.path.join(t, "repos.txt"), "acme-org/web\nacme-org/app.x\n")
        env = dict(os.environ, ORG_AUDIT_BASE_URL="file://" + t, ORG_AUDIT_REVIEW_CHECKS=os.path.join(t, "rc.sh"))
        r = subprocess.run([sys.executable, DRIVER, "--repos", os.path.join(t, "repos.txt"), "--out", res],
                           capture_output=True, text=True, env=env)
        check(r.returncode == 0, f"driver: {r.stdout} {r.stderr}")

        def inventory(*extra):
            code, out, err = ti.run("--org", "acme-org", "--out", inv, "--results-dir", res, *extra)
            state = {m[1]: m[2] for m in re.finditer(r"^NOT CHECKED: acme-org/(\S+) \((.+)\)$", out, re.M)}
            return code, out, state

        code, out, state = inventory()
        check("web" not in state and "app.x" not in state, f"driver output counts: {out}")
        check(state.get("app") == "not run", f"app.x must not cover app: {out}")
        check(code == 1 and "coverage: 8 repos: 2 covered, 0 partial, 0 failed, 6 not run" in out, out)

        write(os.path.join(res, "acme-org__empty.json"), "[]")
        write(os.path.join(res, f"acme-org__empty-{DAY}.json"), "[]")  # right name, but no summary row
        write(os.path.join(res, "acme-org__log.log"), "x")
        with open(os.path.join(res, f"summary-{DAY}.tsv"), "a") as fh:
            fh.write("acme-org/part\tPARTIAL\t1\t-\nacme-org/broke\tFAILED\t-\tclone failed\nacme-org/nofile\tOK\t0\t-\n")
        code, out, state = inventory()
        check(state.get("empty") == "not run" and state.get("log") == "not run", f"[] and one-byte log: {out}")
        check(state.get("part") == "partial" and state.get("broke") == "failed" and state.get("nofile") == "not run", out)
        check("2 covered, 1 partial, 1 failed, 4 not run" in out, f"totals add up: {out}")

        web = os.path.join(res, f"acme-org__web-{DAY}.json")
        for body in ("x", "{}", ""):
            write(web, body)
            check(inventory()[2].get("web") == "not run", f"broken result {body!r} must not count")
        write(web, json.dumps([]))
        os.utime(web, (time.time() - 40 * 86400,) * 2)
        check(inventory()[2].get("web") == "not run", "stale result file")
        check("web" not in inventory("--max-age-days", "60")[2], "max-age-days widens it")
        os.utime(web)

        # a newer run that failed replaces an older OK row
        write(os.path.join(res, "summary-20000101.tsv"), "acme-org/broke\tOK\t0\t-\n")
        write(os.path.join(res, "acme-org__broke-20000101.json"), "[]")
        check(inventory()[2].get("broke") == "failed", "newest summary wins")

        # a stale or misnamed summary is not read
        old = os.path.join(res, "summary-20000102.tsv")
        write(old, "acme-org/log\tFAILED\t-\tclone failed\n")
        write(os.path.join(res, "summary-20000102-copy.tsv"), "acme-org/empty\tFAILED\t-\tclone failed\n")
        os.utime(old, (time.time() - 40 * 86400,) * 2)
        state = inventory()[2]
        check(state.get("log") == "not run", f"stale summary is ignored: {state}")
        check(state.get("empty") == "not run", f"misnamed summary is ignored: {state}")
        check(inventory("--max-age-days", "60")[2].get("log") == "failed", "max-age-days also widens the summaries")
    print(f"Tests: {n}/{n}")


if __name__ == "__main__":
    main()
