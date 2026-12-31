#!/usr/bin/env python3
"""semgrep-live-tests.sh runs one test per core, so every semgrep a test starts must get one job (issue #2798)."""
import os
import subprocess
import tempfile
import unittest

RUNNER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "semgrep-live-tests.sh")
FAKE = '#!/bin/sh\necho "$*" >>"$SEEN"\n'
CALLS = "semgrep --config r.yml -- 'a b.py'\nsemgrep scan --json -- x.py\n"
# a job count already given must not be repeated (semgrep exits 2); behind -- it is a file name, not an option
OWN = ["-j 2 x.py", "-j2 x.py", "--jobs 2 x.py", "scan --jobs=2 x.py"]
CALLS += "".join(f"semgrep {c}\n" for c in OWN) + "semgrep -- -j\n"


class InnerJobs(unittest.TestCase):
    def test_each_inner_semgrep_gets_one_job(self):
        with tempfile.TemporaryDirectory() as d:
            seen = os.path.join(d, "seen")
            with open(os.path.join(d, "semgrep"), "w", encoding="utf-8") as fh:
                fh.write(FAKE)
            os.chmod(os.path.join(d, "semgrep"), 0o755)
            for n in range(3):
                with open(os.path.join(d, f"test-{n}.sh"), "w", encoding="utf-8") as fh:
                    fh.write("# semgrep-live-test\n" + CALLS)
            env = dict(os.environ, PATH=d + os.pathsep + os.environ["PATH"], SEEN=seen)
            run = subprocess.run(["bash", RUNNER, d], env=env, capture_output=True, text=True, timeout=60)
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
            with open(seen, encoding="utf-8") as fh:
                got = sorted(fh.read().split("\n")[:-1])
        self.assertEqual(got, sorted(["--jobs 1 --config r.yml -- a b.py"] * 3 + ["scan --jobs 1 --json -- x.py"] * 3
                         + ["--jobs 1 -- -j"] * 3 + OWN * 3))


if __name__ == "__main__":
    unittest.main()
