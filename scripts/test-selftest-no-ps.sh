#!/usr/bin/env bash
# serial_gate.py and lane_guard.py where process data is refused (a sandbox that denies `ps`): their self-tests
# name the cases they cannot check instead of failing, fail them under CI, and `run --singleton` gives the true
# reason. The refusal is planted with a sitecustomize.py that every child Python inherits (macOS and Linux).
set -u
ROOT=$(cd "$(dirname "$0")/.." && pwd)
SG="$ROOT/.claude/skills/agentic-delivery/scripts/serial_gate.py"
LG="$ROOT/.claude/skills/agentic-delivery/scripts/lane_guard.py"
W=$(mktemp -d "${TMPDIR:-/tmp}/no-ps.XXXXXX") || exit 1
trap 'rm -rf "$W"' EXIT
export PERUN_WAIT_LEDGER="$W/waits"
fail=0
ok() { if [ "$2" -eq 0 ]; then echo "PASS  $1"; else echo "FAIL  $1"; fail=1; tail -n 8 "$W/out"; fi; }

# PS_STUB=deny refuses all process data; PS_STUB=foreign refuses it for other processes only.
cat >"$W/sitecustomize.py" <<'PY'
import builtins, os, re, subprocess

mode = os.environ.get("PS_STUB")
if mode:
    real_open, real_popen = builtins.open, subprocess.Popen.__init__

    def refused(pid):
        return mode == "deny" or pid != str(os.getpid())

    def open_(file, *a, **k):
        m = re.match(r"/proc/(\d+)/stat$", str(file))
        if m and refused(m.group(1)):
            raise PermissionError(1, "Operation not permitted", str(file))
        return real_open(file, *a, **k)

    def popen_(self, args, *a, **k):
        if isinstance(args, list) and args[:1] == ["ps"]:
            if refused(args[-1]):
                raise PermissionError(1, "Operation not permitted", "ps")
            args = ["echo", "S" if "stat=" in args else "started-" + args[-1]]
        real_popen(self, args, *a, **k)

    builtins.open, subprocess.Popen.__init__ = open_, popen_
PY

# st <mode> <CI value> <script>: run a self-test with the stand-in; output in $W/out, exit code returned
st() { env PYTHONPATH="$W" PS_STUB="$1" CI="$2" python3 "$3" --selftest >"$W/out" 2>/dev/null; }
has() { grep -qE -- "$1" "$W/out"; }

SG_CASES='singleton-second-start-adopts, singleton-adopts-without-build-id, singleton-stale-build-not-adopted, singleton-survives-wrapper-sigkill, singleton-stale-exit-75-with-marker'
for pair in "$SG|$SG_CASES|5" "$LG|wait-pid-exits-ok|1"; do
  s=${pair%%|*}; rest=${pair#*|}; names=${rest%|*}; n=${rest##*|}; b=$(basename "$s")

  st deny "" "$s"; ok "$b: refused, no CI: exit 0" $?
  has "^NOT CHECKED here: $names \(process data cannot be read\)$"; ok "$b: refused, no CI: names the cases" $?
  tail -n 1 "$W/out" | grep -qE "^SELFTEST OK: ([0-9]+)/\1, $n not checked$"; ok "$b: refused, no CI: last line counts them" $?

  st deny 1 "$s"; [ $? -eq 1 ]; ok "$b: refused under CI: exit 1" $?
  miss=0; for c in ${names//,/}; do has "^  - $c: " || miss=1; done
  [ "$miss" -eq 0 ] && ! has 'NOT CHECKED|not checked'; ok "$b: refused under CI: the same cases fail" $?

  st foreign "" "$s"; [ $? -eq 1 ] && ! has 'NOT CHECKED|not checked'; ok "$b: only another process refused: nothing switched off" $?
done

# a fault in _proc_start itself must fail the self-test, not switch its cases off
awk '{ print } /^def _proc_start\(/ { print "    return None" }' "$SG" >"$W/broken_gate.py"
st foreign "" "$W/broken_gate.py"; [ $? -eq 1 ] && ! has 'NOT CHECKED|not checked'; ok "serial_gate.py: broken _proc_start: red, not switched off" $?

# run --singleton against a held lock: the reason given depends on whether own process data can be read
cat >"$W/held.py" <<'PY'
import fcntl, json, os, subprocess, sys

gate, lock_dir, ran = sys.argv[1:]
os.makedirs(lock_dir)
fd = os.open(os.path.join(lock_dir, "lock"), os.O_RDWR | os.O_CREAT, 0o644)
fcntl.flock(fd, fcntl.LOCK_EX)
os.write(fd, json.dumps({"pid": os.getpid(), "pid_start": "ps:x"}).encode())
sys.exit(subprocess.run([sys.executable, gate, "run", "--singleton", "--lock-dir", lock_dir, "--",
                         sys.executable, "-c", f"open({ran!r}, 'w')"]).returncode)
PY
env PYTHONPATH="$W" PS_STUB=deny python3 "$W/held.py" "$SG" "$W/l1" "$W/ran" >"$W/out" 2>&1; rc=$?
[ "$rc" -eq 75 ] && [ ! -e "$W/ran" ] && has '^SERIAL_GATE: ORPHAN_HOLDER$'; ok "singleton, refused: marker, 75, nothing started" $?
has 'process start times cannot be read here.*both the holder and this command.*stop the holder only if it is yours' && ! has 'reused pid'
ok "singleton, refused: says why" $?
env PYTHONPATH="$W" PS_STUB=foreign python3 "$W/held.py" "$SG" "$W/l2" "$W/ran" >"$W/out" 2>&1; rc=$?
[ "$rc" -eq 75 ] && has 'reused pid' && ! has 'cannot be read here'; ok "singleton, only another process refused: usual reason" $?
exit "$fail"
