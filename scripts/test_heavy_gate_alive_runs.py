#!/usr/bin/env python3
"""heavy_gate counts every living test run, not only the leases of heavy ones. Offline: the process list is a fixture file."""
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

S = Path(__file__).resolve().parent.parent / ".claude" / "skills" / "agentic-delivery" / "scripts"
sys.path.insert(0, str(S))
import heavy_gate  # noqa: E402

# Three small runs, one of them with a child run and two workers under it: three in all.
RUNS = """100 1 claude
200 100 /bin/zsh -c eval 'python3 -m pytest a.py'
201 200 /usr/local/bin/Python -m pytest a.py
300 100 bash scripts/test-thing.sh
301 300 python3 scripts/test_thing.py
400 100 node /x/node_modules/.bin/vitest run a.test.ts
401 400 node /x/node_modules/vitest/dist/worker.js
402 400 /usr/bin/python3 -u -c import sys
500 100 cat scripts/test_thing.py
"""


class AliveRuns(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.d = Path(td.name)

    def gate(self, cmd, table, cores):
        (self.d / "ps").write_text(table)
        env = dict(os.environ, PERUN_GATE_PS=str(self.d / "ps"), PERUN_GATE_CORES=str(cores), PERUN_GATE_LOAD1="0",
                   PERUN_GATE_FREE_RAM_PCT="90", PERUN_HEAVY_DIR=str(self.d / "leases"), XDG_CACHE_HOME=str(self.d))
        r = subprocess.run([sys.executable, str(S / "heavy_gate.py")], capture_output=True, text=True, env=env,
                           input=json.dumps({"tool_name": "Bash", "cwd": str(self.d), "tool_input": {"command": cmd}}))
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)["hookSpecificOutput"]["permissionDecisionReason"] if r.stdout else ""

    def test_more_runs_than_cores_holds_the_next_heavy_one(self):
        self.assertIn("test-runs-alive 3>2", self.gate("pytest", RUNS, 2))

    def test_controls(self):
        self.assertEqual(self.gate("pytest", RUNS, 3), "")  # one per core is not above it: children and workers count once
        for quick in ("pytest a.py", "bash scripts/test-thing.sh", "git status"):
            self.assertEqual(self.gate(quick, RUNS, 1), "", quick)

    def test_a_run_started_by_a_run_is_not_held(self):
        (self.d / "ps").write_text(RUNS + f"{os.getpid()} 300 python3\n")
        os.environ["PERUN_GATE_PS"] = str(self.d / "ps")
        self.addCleanup(os.environ.pop, "PERUN_GATE_PS")
        self.assertEqual(heavy_gate.alive_runs(heavy_gate.DEFAULT_PATTERNS), (3, True))

    def test_unreadable_list_says_not_counted_and_keeps_todays_verdict(self):
        self.assertEqual(self.gate("pytest", "", 4), "")
        out = subprocess.run([sys.executable, str(S / "heavy_gate.py")], capture_output=True, text=True,
                             env=dict(os.environ, PERUN_GATE_PS=str(self.d / "absent"), PERUN_GATE_CORES="4", PERUN_GATE_LOAD1="99",
                                      PERUN_GATE_FREE_RAM_PCT="90", PERUN_HEAVY_DIR=str(self.d / "leases")),
                             input=json.dumps({"tool_name": "Bash", "tool_input": {"command": "pytest"}})).stdout
        self.assertIn("HOLD load-high; test runs not counted", out)

    def test_counting_a_busy_table_is_cheap(self):
        (self.d / "ps").write_text("".join(f"{i} 1 /usr/libexec/daemon{i} --flag value\n" for i in range(2, 2002)))
        os.environ["PERUN_GATE_PS"] = str(self.d / "ps")
        self.addCleanup(os.environ.pop, "PERUN_GATE_PS")
        t0 = time.process_time()
        self.assertEqual(heavy_gate.alive_runs(heavy_gate.DEFAULT_PATTERNS), (0, False))
        self.assertLess(time.process_time() - t0, 0.5)  # ~10x slack over the measured cost, for a loaded CI runner


if __name__ == "__main__":
    unittest.main()
