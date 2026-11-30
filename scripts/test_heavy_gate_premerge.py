#!/usr/bin/env python3
"""heavy_gate.verdict() does not count the merge pool's pre-push (pre-merge) leases while load is low and fewer than 3 are held."""
import os, subprocess, sys, tempfile, time
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, ".claude/skills/agentic-delivery/scripts"))
import heavy_gate
top = tempfile.mkdtemp(prefix="dcr-hg-pre.")
heavy = os.path.join(top, "heavy")
os.makedirs(heavy)
procs = [subprocess.Popen(["sleep", "60"]) for _ in range(3)]
os.environ.update(PERUN_HEAVY_DIR=heavy, PERUN_GATE_FREE_RAM_PCT="60", PERUN_POLICY=os.path.join(top, "none.json"))
open(os.environ["PERUN_POLICY"], "w").write("{}")


def run(kinds, load1, cores=2, excl=False):
    for f in os.listdir(heavy):
        os.unlink(os.path.join(heavy, f))
    for p, k in zip(procs, kinds):
        open(os.path.join(heavy, str(p.pid)), "w").write(f"{p.pid} {int(time.time())} {k}")
    ex = os.path.join(top, "heavy.exclusive")
    if excl:
        open(ex, "w").write(f"{procs[0].pid} {int(time.time())}")
    elif os.path.exists(ex):
        os.unlink(ex)
    os.environ.update(PERUN_GATE_LOAD1=str(load1), PERUN_GATE_CORES=str(cores))
    return heavy_gate.verdict()[0]


try:
    assert run(["pre-push"] * 2, 0.2) is None, "2 pool leases + low load must open"
    assert "heavy-lease-full" in run(["pre-push"] * 3, 0.2), "3 pool leases count"
    assert "heavy-lease-full" in run(["train"], 0.2, cores=1), "train base-check lease closes"
    assert "gate running" in run(["pre-push"], 0.2, excl=True), "exclusive holder closes"
    assert "heavy-lease-full" in run(["pre-push"] * 2, 1.5), "high load counts them"
    assert "heavy-lease-full" in run(["pre-push", "heavy", "heavy"], 0.2), "other heavy leases still count"
    print("ok: pre-merge lease exemption")
finally:
    for p in procs:
        p.kill()
