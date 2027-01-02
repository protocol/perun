#!/usr/bin/env python3
"""Tests: audit_sweep --recheck. A stored report row is checked again by (tool, rule, file) counts, never by line number: "gone" needs zero,
the file still committed in place and proof that the tool ran; a renamed file, a tool that did not run, a gap row or a failed run is
"could not run" (exit 3). The scan is faked (AUDIT_SWEEP_CHECKS); the last case runs the shipped review_checks.sh with --only."""
import json, os, subprocess, sys, tempfile

D = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".claude", "skills", "deep-code-review", "scripts")
S = os.path.join(D, "audit_sweep.py")
ok = 0


def check(c, msg):
    global ok
    if not c:
        sys.exit(f"FAIL: {msg}")
    ok += 1


def row(line, tool="bandit", rule="B602", file="app.py", message="shell=True"):
    return {"file": file, "line": line, "rule": rule, "message": message, "text": f"{rule}: {message}", "tool": tool}


def repo(t):
    p = os.path.join(t, "acme")
    os.makedirs(p)
    with open(os.path.join(p, "app.py"), "w") as fh:
        fh.write("x = 1\n")
    subprocess.run(["git", "-C", p, "init", "-q"], check=True, capture_output=True)
    commit(p)
    return p


def commit(p):
    for a in (["add", "-A"], ["-c", "user.email=jane@example.com", "-c", "user.name=Jane Smith", "commit", "-q", "--allow-empty", "-m", "a"]):
        subprocess.run(["git", "-C", p, *a], check=True, capture_output=True)


def recheck(t, p, stored, now, ran="bandit", code=0, *extra):
    report, rows, fake, argv = (os.path.join(t, n) for n in ("report.json", "now.json", "checks.sh", "argv.txt"))
    for path, data in ((report, stored), (rows, now)):
        with open(path, "w") as fh:
            json.dump(data, fh)
    with open(fake, "w") as fh:
        fh.write(f'echo "$*" >> "{argv}"; cat "{rows}"\n'
                 f'echo "noise=${{REVIEW_NOISE_RE-unset}}." >> "{argv}"\n'
                 f'echo "review_checks: 0 findings; 0 files excluded; analyzers ran: {ran}; skipped (not installed): none" >&2; exit {code}\n')
    r = subprocess.run([sys.executable, S, "--local", p, "--recheck", report, *extra], capture_output=True, text=True,
                       env=dict(os.environ, AUDIT_SWEEP_CHECKS=fake))
    return r.returncode, r.stdout + r.stderr, argv


def main():
    with tempfile.TemporaryDirectory() as t:
        p = repo(t)
        two = [row(3), row(9)]
        rc, out, argv = recheck(t, p, two, [row(12)])
        check(rc == 1 and "bandit B602 app.py: 2 before, 1 now: still there" in out, f"one of two fixed: {rc} {out}")
        with open(argv) as fh:
            flags = fh.read()
        check("--only bandit" in flags and "--full" in flags, f"only the finding's tool, whole tree: {flags}")
        check("noise=." in flags, f"no fixtures/ skip on a re-check: {flags}")
        rc, out, _ = recheck(t, p, [row(3, tool="trivy")], [], ran="trivy, trivy(secret-only)")
        check(rc == 3 and "could not run: only a partial run: trivy(secret-only)" in out, f"partial run: {rc} {out}")
        rc, out, _ = recheck(t, p, [dict(row(3, tool="route-auth"), new=True)], [], ran="route-auth")
        check(rc == 3 and "could not run: a route-auth row" in out, f"diff-review route rows: {rc} {out}")
        rc, out, _ = recheck(t, p, two, [])
        check(rc == 0 and "2 before, 0 now: gone" in out, f"all fixed: {rc} {out}")
        rc, out, _ = recheck(t, p, two, [], ran="semgrep")
        check(rc == 3 and "could not run: bandit did not run" in out, f"tool did not run: {rc} {out}")
        gap = {"file": "", "line": 0, "rule": "not-checked", "message": "timeout 600s", "text": "not-checked: timeout 600s", "tool": "bandit"}
        rc, out, _ = recheck(t, p, two, [gap])
        check(rc == 3 and "could not run: timeout 600s" in out and "gone" not in out, f"cut off: {rc} {out}")
        rc, out, _ = recheck(t, p, two, [], code=1)
        check(rc == 3 and "could not run: scanner exit 1" in out, f"failed run: {rc} {out}")
        rc, out, _ = recheck(t, p, [row(1, message="(showing 3 of 9; REVIEW_FIXTURE_ROWS=all for every row)")], [])
        check(rc == 3 and "could not run" in out, f"summary row: {rc} {out}")
        rc, out, _ = recheck(t, p, [row(3), row(4, file="gone.py")], [], "bandit", 0, "--file", "app.py")
        check(rc == 0 and "gone.py" not in out, f"--file selects one finding: {rc} {out}")
        rc, out, _ = recheck(t, p, two, [], "bandit", 0, "--rule", "B999")
        check(rc == 2, f"no matching finding: {rc} {out}")
        app = os.path.join(p, "app.py")
        for text, want in (("x = 2\n", "app.py is not committed"), ("x = 1  # nosec\n", "switches a check off")):
            with open(app, "w") as fh:
                fh.write(text)
            if "nosec" in text:
                commit(p)
            rc, out, _ = recheck(t, p, two, [])
            check(rc == 3 and f"could not run: " in out and want in out and "gone" not in out, f"{want}: {rc} {out}")
        with open(app, "w") as fh:
            fh.write("x = 1\n")
        commit(p)
        with open(os.path.join(p, ".bandit"), "w") as fh:
            fh.write("[bandit]\nskips: B602\n")
        rc, out, _ = recheck(t, p, two, [])
        check(rc == 3 and ".bandit is not committed" in out and "gone" not in out, f"new tool config, uncommitted: {rc} {out}")
        commit(p)
        rc, out, _ = recheck(t, p, two, [])
        check(rc == 3 and ".bandit changed since the report" in out and "gone" not in out, f"tool config committed after the report: {rc} {out}")
        with open(os.path.join(p, "new.py"), "w") as fh:
            fh.write("x = 1\n")
        subprocess.run(["git", "-C", p, "add", "-A"], check=True)
        rc, out, _ = recheck(t, p, [row(1, file="new.py")], [])
        check(rc == 3 and "could not run: new.py" in out, f"never committed, so never scanned: {rc} {out}")
        os.rename(os.path.join(p, "app.py"), os.path.join(p, "main.py"))
        subprocess.run(["git", "-C", p, "add", "-A"], check=True)
        rc, out, _ = recheck(t, p, two, [])
        check(rc == 3 and "could not run: app.py" in out, f"renamed file: {rc} {out}")

        # the shipped hub: --only runs that one tool and no other
        with open(os.path.join(p, "a.sh"), "w") as fh:
            fh.write("#!/bin/sh\nif then\n")
        for a in (["add", "-A"], ["-c", "user.email=jane@example.com", "-c", "user.name=Jane Smith", "commit", "-q", "-m", "b"]):
            subprocess.run(["git", "-C", p, *a], check=True, capture_output=True)
        r = subprocess.run(["bash", os.path.join(D, "review_checks.sh"), "--repo", p, "--full", "--only", "bash-n"],
                           capture_output=True, text=True, env=dict(os.environ, REVIEW_OFFLINE="1"))
        check(r.returncode == 0 and "analyzers ran: bash-n;" in r.stderr, f"--only: {r.returncode} {r.stderr}")
        check({x["tool"] for x in json.loads(r.stdout) if x["rule"] != "not-checked"} == {"bash-n"}, f"--only rows: {r.stdout}")

        check(not os.path.exists(os.path.join(p, ".git", "review-checks-last.json")), "--only: must not stand in for the last whole scan")
        typo = subprocess.run(["bash", os.path.join(D, "review_checks.sh"), "--repo", p, "--full", "--only", "bahs-n"],
                              capture_output=True, text=True, env=dict(os.environ, REVIEW_OFFLINE="1"))
        check(any(x["rule"] == "not-checked" and "--only bahs-n: no check of that name ran" in x["message"] for x in json.loads(typo.stdout)),
              f"--only with a mistyped name: {typo.returncode} {typo.stdout} {typo.stderr}")

        with open(os.path.join(p, "Dockerfile"), "w") as fh:  # a built-in check that no scanner name stands for: it always runs
            fh.write("FROM ubuntu:24.04\nRUN chmod 777 /app\n")
        commit(p)
        own = subprocess.run(["bash", os.path.join(D, "review_checks.sh"), "--repo", p, "--full", "--only", "dockerfile-chmod"],
                             capture_output=True, text=True, env=dict(os.environ, REVIEW_OFFLINE="1"))
        check("dockerfile-chmod" in {x["tool"] for x in json.loads(own.stdout)} and "no check of that name ran" not in own.stdout,
              f"--only with a built-in check: {own.returncode} {own.stdout}")

        with open(os.path.join(p, "ok.json"), "w") as fh:  # jq judges valid files in one batch, outside run_one
            fh.write("{}\n")
        commit(p)
        batch = subprocess.run(["bash", os.path.join(D, "review_checks.sh"), "--repo", p, "--full", "--only", "jq"],
                               capture_output=True, text=True, env=dict(os.environ, REVIEW_OFFLINE="1"))
        check("no check of that name ran" not in batch.stdout, f"--only jq on valid files: {batch.returncode} {batch.stdout}")

        # end to end over the shipped hub: its own rows as the report, before and after the fix
        report = os.path.join(t, "real.json")
        with open(report, "w") as fh:
            fh.write(r.stdout)
        cmd, env = [sys.executable, S, "--local", p, "--recheck", report], dict(os.environ, REVIEW_OFFLINE="1")
        env.pop("AUDIT_SWEEP_CHECKS", None)
        r = subprocess.run(cmd, capture_output=True, text=True, env=env)
        check(r.returncode == 1 and "now: still there" in r.stdout, f"real hub, unfixed: {r.returncode} {r.stdout} {r.stderr}")
        with open(os.path.join(p, "a.sh"), "w") as fh:
            fh.write("#!/bin/sh\ntrue\n")
        subprocess.run(["git", "-C", p, "-c", "user.email=jane@example.com", "-c", "user.name=Jane Smith", "commit", "-qam", "c"], check=True)
        r = subprocess.run(cmd, capture_output=True, text=True, env=env)
        check(r.returncode == 0 and "0 now: gone" in r.stdout, f"real hub, fixed: {r.returncode} {r.stdout} {r.stderr}")
    print(f"ok: {ok} checks")


if __name__ == "__main__":
    main()
