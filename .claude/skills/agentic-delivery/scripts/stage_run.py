#!/usr/bin/env python3
"""stage_run.py — run one train/pregate/hook stage under the machine-wide heavy lease with a wall-clock timeout.

  stage_run.py [--name NAME] [--timeout MIN] [--wait SECS] -- CMD...

WHY: heavy_gate.py only gates the agent's own Bash calls. A train, a pregate or a git hook starts its tests from a
subprocess, so nothing capped them (load1 124 on 44 cores) and nothing bounded them (one train held the heavy slot over 5h).

What it does: (1) first reaps leases left by a stage_run that was SIGKILLed (see below). (2) takes the same non-exclusive
lease heavy_gate.py counts (perun_policy.heavy_acquire, the slot cap from perun_policy.heavy_slots), retrying every second
for up to --wait SECS (default $PERUN_HEAVY_WAIT_SECS or 600); a slot still full then is a DEFER: CMD never runs, it prints
"DEFER: stage ..." and exits 75. Admission (policy `train_gate`, see perun_policy.train_gate): the lease of `train-browser` is kind
`browser`, any other `train-*` stage `train`; with `enforce` a browser stage waits for a free browser slot and a train stage waits
while a browser lease is live and the prepared-train cap is full (held up to $PERUN_TRAIN_GATE_WAIT_SECS, default the stage timeout minus 60s, then DEFER 75: retry, never a RED); `shadow` (default) only prints WOULD-BLOCK. (3) runs CMD in its own process group. (4) past the timeout it kills the group (TERM, then
KILL after 5s), prints "stage-timeout: NAME ..." to stderr and exits 124. The lease is released on every exit, including SIGTERM
and SIGHUP (handled from before the slot wait; the stage's group is killed, exit 128+signal) and the death of the parent process
(noticed within 2s: the stage's group is killed, exit 129). A timeout or wait that is nan, inf or negative exits 2 (fail closed).
--probe runs no command: it waits for a free slot, gives it straight back and exits 0 (75 when none freed in --wait).
Exit codes: 75 = deferred and 124 = timed out are infrastructure results, never a verdict on CMD, so callers must not read
them as RED. To keep them unambiguous, a CMD that itself exits 75 or 124 is reported as 1. 69 = COULD NOT RUN (CMD could not be
started, or exited 126/127: a command missing or not executable; a CMD's own 69 passes through and means the same), never a verdict
either. Any other exit is CMD's.
--hook (git hooks): no heavy lease; past the timeout it exits 124 with "COULD-NOT-CHECK: hook exceeded Ns; index.lock holder:
<pid cmd | unknown>" (the holder is only reported, never signalled; the commit is not allowed through).
The timeout is stretched by max(1, load1/cores) (capped 3x) measured when the stage starts, so a busy host does not kill a healthy
stage; --hook is never stretched. Timeout minutes: --timeout, else $PERUN_STAGE_TIMEOUT_MIN, else policy key `stage_timeout_min` (default 120); 0 = no limit.
A malformed policy fails closed (exit 2). While it waits for a slot or the train gate it prints "stage_run: stage NAME: queued Ns (REASON)" to stderr every
PERUN_QUEUE_NOTE_SECS seconds (default 120, defined once in serial_gate.py); the DEFER lines and exit codes are unchanged. A wait of at least 1 s that ends
(acquired or DEFER) appends one line to the wait ledger (PERUN_WAIT_LEDGER, else <git-common-dir>/lock-wait.jsonl; see train_yield.py).
Side effects: one lease file under the heavy dir, refreshed every 10 minutes; the wait-ledger line.

Port: a `train-*` stage (VERIFY_CMD, BROWSER_CMD, each RERUN_CMD run) gets TRAIN_PORT in its environment, a free loopback port picked per stage
by binding port 0, and PORT set to the same number when the caller left it unset. Point the server at $TRAIN_PORT (or $PORT) instead of a
fixed number so parallel trains and re-runs never collide (EADDRINUSE); a TRAIN_PORT already set by the caller is kept. A PORT the caller set that
differs from TRAIN_PORT is left alone with one stderr warning. An EADDRINUSE the stage prints is not mapped to DEFER (75): stage_run does not read stage output.

Lease file: `<pid> <start epoch> heavy <pid start time> <child pgid> <child start time> <host>`
(a lease from another host is ignored: its pids mean nothing here). If stage_run is SIGKILLed its child
keeps running and the pid may be reused: perun_policy._leases ignores a lease whose recorded pid start time no longer matches,
and the next stage_run kills the group of such a dead lease when the child (same pgid and start time) is still alive, then
removes the lease (a stale lease in the macOS sandbox fallback dir is only removed, its group never signalled).
ponytail: a group whose leader already exited but whose grandchildren live on is not found; add a
`ps -g` sweep if that is measured.
"""
from __future__ import annotations
import argparse
import contextlib
import math
import os
import re
import signal
import socket
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import host_probe  # noqa: E402
import perun_policy as pp  # noqa: E402
import serial_gate  # noqa: E402  (QUEUE_NOTE_SECS: the one definition of the queue-line interval)
import train_yield  # noqa: E402  (record_wait: the one wait-ledger writer)

DEFER, TIMEOUT, NORUN = 75, 124, 69


def stage_env(name: str):
    """Child env for a `train-*` stage: TRAIN_PORT (and PORT when unset) = a free loopback port the OS just handed out (bind 0), so parallel
    trains and every re-run get their own server port instead of colliding on a fixed one (EADDRINUSE). A TRAIN_PORT the caller set is kept.
    None (inherit) for any other stage. ponytail: the port is released before the child binds it, so an unrelated process could still
    grab it in that gap; the child retrying on EADDRINUSE is the upgrade if that is measured. Likewise an EADDRINUSE the stage prints is not
    mapped to DEFER (75) here: stage_run never reads the child's output; teeing it and matching the error is the upgrade if that is measured.
    A PORT the caller set that differs from TRAIN_PORT gets one stderr warning: a server bound to it can still collide across trains."""
    if not name.startswith("train-"):
        return None
    env = dict(os.environ)
    if "TRAIN_PORT" not in env:
        try:
            with socket.socket() as s:
                s.bind(("127.0.0.1", 0))
                env["TRAIN_PORT"] = str(s.getsockname()[1])
        except OSError as e:  # fail open: no port beats a stage that never runs (e.g. a sandbox that forbids local binds)
            print(f"stage_run: no free port for {name} ({e}); TRAIN_PORT left unset", file=sys.stderr)
            return env
    if env.setdefault("PORT", env["TRAIN_PORT"]) != env["TRAIN_PORT"]:
        print(f"stage_run: {name}: PORT={env['PORT']} (set by the caller) differs from TRAIN_PORT={env['TRAIN_PORT']}; "
              "a server bound to PORT can still collide across parallel trains, use $TRAIN_PORT", file=sys.stderr)
    return env


def kill_group(pgid: int, p: subprocess.Popen | None = None) -> bool:
    """TERM the process group, KILL it after a 5s grace; True once the group is gone (`p` is our child, reaped here).
    A PermissionError on the first signal (a group we may not signal) skips the kill with a warning and returns False; it never
    propagates. One after we already signalled the group is macOS answering EPERM for a group of only zombies: that is gone."""
    sent = False
    try:
        for sig in (signal.SIGTERM, signal.SIGKILL):
            os.killpg(pgid, sig)
            sent = True
            for _ in range(50):
                if p is not None:
                    p.poll()
                os.killpg(pgid, 0)
                time.sleep(0.1)
    except ProcessLookupError:
        return True
    except PermissionError as e:
        if sent:
            return True
        print(f"WARN: stage_run: cannot signal process group {pgid} ({e}); not killed", file=sys.stderr)
    return False


LOAD_SCALE_CAP = 3.0


def load_scale(load1, cores) -> float:
    """Timeout multiplier: max(1, load1 / cores), capped at LOAD_SCALE_CAP; 1 when either reading is unknown."""
    return min(LOAD_SCALE_CAP, max(1.0, load1 / cores)) if load1 is not None and cores else 1.0


def lock_holder() -> str:
    """`<pid> <command>` of the process holding this repo's index.lock (lsof), else "unknown". Read-only; never signals it."""
    try:
        gd = subprocess.run(["git", "rev-parse", "--absolute-git-dir"], capture_output=True, text=True, timeout=5).stdout.strip()
        h = subprocess.run(["lsof", "-t", os.path.join(gd, "index.lock")], capture_output=True, text=True, timeout=5).stdout.split()[0]
        return f"{h} {subprocess.run(['ps', '-o', 'command=', '-p', h], capture_output=True, text=True, timeout=5).stdout.strip()}".strip()
    except (OSError, IndexError, subprocess.SubprocessError):
        return "unknown"


BEAT_SECS = 600  # seconds between lease refreshes on a long stage (a module constant so a test can shorten it)


def stamp(d, pid: int, own: str, pgid: int = 0, child: str = "-", kind: str = "heavy") -> None:
    """(Re)write our lease with the process start times; a write error is ignored (the lease already exists or the dir is unusable).
    Atomic (pp.write_lease): a reader never sees a half-written lease."""
    try:
        pp.write_lease(d, pid, f"{pid} {int(time.time())} {kind} {own} {pgid} {child} {pp.HOST}")
    except OSError:
        pass


def reap(d) -> None:
    """Kill the stage child of every lease whose stage_run is dead (or its pid reused), then drop that lease. A lease in any dir but
    `pp.lease_dir()` (the sandbox fallback, which confined code can write) is only dropped: its text never picks a group to signal."""
    own = os.path.realpath(d) == os.path.realpath(pp.lease_dir())
    for f in d.glob("*") if d.is_dir() else []:
        try:
            t = pp.read_lease(f).split()
            pid, pgid = int(t[0]), int(t[4])
        except (OSError, ValueError, IndexError):
            continue
        if len(t) not in (6, 7) or (len(t) == 7 and t[6] != pp.HOST) or (pp._alive(pid) and (t[3] == "-" or pp.pstart(pid) in ("", t[3]))):
            continue
        if own and pgid > 1 and t[5] != "-" and pp.pstart(pgid) == t[5]:
            print(f"stage_run: reaping orphaned stage group {pgid} of dead stage_run {pid}", file=sys.stderr)
            if not kill_group(pgid):
                continue  # not signalable: keep the lease so the next run retries
        f.unlink(missing_ok=True)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="stage_run.py")
    ap.add_argument("--name", default="stage")
    ap.add_argument("--timeout", type=float, help="minutes; 0 = none")
    ap.add_argument("--hook", action="store_true", help="git hook mode: no heavy lease; a timeout reports COULD-NOT-CHECK with the index.lock holder")
    ap.add_argument("--wait", type=float)
    ap.add_argument("--probe", action="store_true", help="only wait for a free heavy slot, then release it and exit 0 (75 = still full); runs no command")
    ap.add_argument("--run-dir", help="unique run dir: created here, REFUSED (exit 1) when it already exists; exported as PERUN_RUN_DIR")
    ap.add_argument("cmd", nargs=argparse.REMAINDER)
    a = ap.parse_args(argv)
    cmd = a.cmd[1:] if a.cmd[:1] == ["--"] else a.cmd
    if not cmd and not a.probe:
        ap.error("no command")
    try:
        pol = pp.load()
    except ValueError as e:
        print(f"stage_run: {e}", file=sys.stderr)
        return 2
    try:
        wait = a.wait if a.wait is not None else float(os.environ.get("PERUN_HEAVY_WAIT_SECS", 600))
        tmo = a.timeout if a.timeout is not None else float(os.environ.get("PERUN_STAGE_TIMEOUT_MIN", pol["stage_timeout_min"]))
    except ValueError as e:  # fail closed on a malformed env value, like a malformed policy
        print(f"stage_run: bad PERUN_HEAVY_WAIT_SECS / PERUN_STAGE_TIMEOUT_MIN ({e})", file=sys.stderr)
        return 2
    if not all(math.isfinite(v) and v >= 0 for v in (wait, tmo)):  # nan/inf/negative would disable the cap or the wait
        print(f"stage_run: timeout and wait must be finite and >= 0 (timeout {tmo:g}m, wait {wait:g}s)", file=sys.stderr)
        return 2
    if a.run_dir:
        try:
            os.makedirs(a.run_dir)
        except FileExistsError:
            print(f"stage_run: run dir {a.run_dir} already exists; refusing to reuse a run id (pick a fresh one)", file=sys.stderr)
            return 1
        os.environ["PERUN_RUN_DIR"] = a.run_dir
    pid, d, t0, ppid0 = os.getpid(), pp.lease_dir() if a.hook else pp.writable_lease_dir(), time.time(), os.getppid()  # a hook takes no lease: no probe
    leased = not a.hook  # a commit hook is a fast check, not a heavy job: no lease, no slot wait
    cls = "browser" if a.name == "train-browser" else "train" if a.name.startswith("train-") else "pre-push" if a.name == "pre-push" else "heavy"  # train_gate classes; pre-push is tagged so heavy_gate can exempt the pool's short pre-merge checks
    enforce = pol["train_gate"] == "enforce"
    kind = cls if pol["train_gate"] != "off" else "heavy"  # shadow tags the lease too, so WOULD-BLOCK sees real runs; off leaves the format untouched
    w = dict(x.split("=", 1) for x in os.environ.get("PERUN_STAGE_WEIGHTS", "").split(",") if "=" in x).get(a.name, "")  # static per-stage weight
    if re.fullmatch(r"\d{1,3}(\.\d{1,2})?", w) and float(w) > 0:
        kind = f"{kind}@{w}"
    gate_wait = float(os.environ.get("PERUN_TRAIN_GATE_WAIT_SECS", max(0, (tmo * 60 if tmo > 0 else 1800) - 60)))  # train_gate hold, kept under the stage's own budget
    warned = held = False
    last = t0  # last queue line (or the start of the wait)
    gated = False  # the wait was ever held by the train gate (names the ledger line)
    kid = [None]

    def stop(sig, _frame):  # SIGTERM/SIGHUP, also during the slot wait: kill our stage group, drop a lease not yet owned by `finally`
        if kid[0] is not None:
            kill_group(kid[0].pid, kid[0])
        else:
            pp.heavy_release(d, pid)
        sys.exit(128 + sig)

    for sg in (signal.SIGTERM, signal.SIGHUP):  # installed before the slot wait: a stage_run waiting for a slot must not leave its lease behind
        signal.signal(sg, stop)
    while leased:
        if os.getppid() != ppid0:  # parent died (reparented): nobody is waiting for this stage any more
            print(f"stage_run: stage {a.name}: parent exited during the slot wait; not run", file=sys.stderr)
            return 129
        try:
            reap(d)
            load1, cores = host_probe.read_load1_and_cores()
            slots = pp.heavy_slots(cores or os.cpu_count() or 1, load1, pol["tokens"], host_probe.read_cpu_idle_pct())
            with pp.gate_lock(d) if enforce else contextlib.nullcontext():
                why = pp.train_gate(d, cls, pol["heavy_trains"], pid) if pol["train_gate"] != "off" else ""
                held = bool(why) and enforce
                if why and not enforce and not warned:
                    print(f"WOULD-BLOCK: stage {a.name}: {why} (train_gate=shadow, not held)", file=sys.stderr)
                    warned = True
                if not held and pp.heavy_acquire(d, slots, pid, kind if kind != "heavy" else None):
                    break
        except OSError as e:  # lease dir unwritable: run unleased, still timed (same stance as train_land's exclusive lease)
            print(f"WARN: stage {a.name}: heavy lease unavailable ({e}); running without it", file=sys.stderr)
            leased = False
            break
        if held and time.time() - t0 >= gate_wait:
            train_yield.record_wait("train-gate", time.time() - t0, "deferred")
            print(f"DEFER: stage {a.name}: train_gate held it {gate_wait:g}s ({why}); not run, retry later (exit {DEFER}, not a RED)", file=sys.stderr)
            return DEFER
        if not held and time.time() - t0 >= wait:
            train_yield.record_wait("train-gate" if gated else "heavy-slot", time.time() - t0, "deferred")
            print(f"DEFER: stage {a.name}: heavy slots full after {wait:g}s; not run (exit {DEFER}, not a RED)", file=sys.stderr)
            return DEFER
        gated = gated or held
        if time.time() - last >= serial_gate.QUEUE_NOTE_SECS:  # a waiter on a slot is never silent (#1574)
            last = time.time()
            print(f"stage_run: stage {a.name}: queued {int(last - t0)}s ({why if held else 'heavy slots full'})", file=sys.stderr, flush=True)
        time.sleep(1)
    if leased:
        train_yield.record_wait("train-gate" if gated else "heavy-slot", time.time() - t0, "acquired")
    if a.probe:  # a slot was free: report that and give it back (the caller retakes it with its own stage_run)
        if leased:
            pp.heavy_release(d, pid)
        return 0
    if tmo > 0 and not a.hook:  # a loaded host runs the same stage slower: stretch the budget instead of killing a healthy stage
        scale = load_scale(*host_probe.read_load1_and_cores())
        if scale > 1:
            tmo = min(tmo * scale, max(tmo, pp.LEASE_TTL / 60))  # never past the lease TTL (unless the base budget already is)
            print(f"stage_run: stage {a.name}: load {scale:.2f}x cores; timeout stretched to {tmo:g}m", file=sys.stderr)
    own = pp.pstart(pid) or "-"
    if leased:
        stamp(d, pid, own, kind=kind)
    try:
        try:
            p = subprocess.Popen(cmd, start_new_session=True, env=stage_env(a.name))
        except OSError as e:
            print(f"stage_run: stage {a.name}: COULD NOT RUN: {e.strerror}: {cmd[0]} (exit {NORUN}, not a RED)", file=sys.stderr)
            return NORUN
        kid[0] = p
        child = pp.pstart(p.pid) or "-"
        if leased:
            stamp(d, pid, own, p.pid, child, kind)
        deadline = time.time() + tmo * 60 if tmo > 0 else None
        beat = time.time()
        try:
            while True:
                left = deadline - time.time() if deadline else 600
                if left <= 0:
                    holder = lock_holder() if a.hook else ""  # read before the kill; only our own stage group is ever signalled
                    if not kill_group(p.pid, p):
                        leased = False  # could not kill: keep the lease file (it records the group) so the next run retries the reap
                    if a.hook:
                        print(f"COULD-NOT-CHECK: hook exceeded {tmo * 60:g}s; index.lock holder: {holder}", file=sys.stderr)
                        return TIMEOUT
                    print(f"stage-timeout: {a.name} killed after {tmo:g}m (process group {p.pid}; exit {TIMEOUT}, not a RED)", file=sys.stderr)
                    return TIMEOUT
                if os.getppid() != ppid0:  # parent died: kill our stage group (the finally releases the lease)
                    print(f"stage_run: stage {a.name}: parent exited; killing the stage's process group", file=sys.stderr)
                    kill_group(p.pid, p)
                    return 129
                try:
                    rc = p.wait(min(left, 2))
                    if rc in (126, 127):  # the shell's own codes: a command was not found or could not be executed
                        print(f"stage_run: stage {a.name}: COULD NOT RUN: a command is missing or not executable (exit {rc} -> {NORUN}, not a RED)", file=sys.stderr)
                        return NORUN
                    return 1 if rc in (DEFER, TIMEOUT) else rc
                except subprocess.TimeoutExpired:
                    if leased and time.time() - beat >= BEAT_SECS:
                        beat = time.time()
                        stamp(d, pid, own, p.pid, child, kind)  # keep the lease inside LEASE_TTL on a long stage
        except KeyboardInterrupt:
            kill_group(p.pid, p)
            return 130
    finally:
        if leased:
            try:
                pp.heavy_release(d, pid)
            except OSError:
                pass


if __name__ == "__main__":
    sys.exit(main())
