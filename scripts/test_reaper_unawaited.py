#!/usr/bin/env python3
"""reaper_lint.py warns when a test signals a helper it started and never waits for it to end (issue #2794)."""
import os
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".claude/skills/deep-code-review/scripts"))
import reaper_lint as r  # noqa: E402

os.environ["PERUN_GATE_CORES"] = "4"  # the lint reads no host value; its rule text names one, so pin it

JS = "const child = spawn('node', ['helper.js'])\nafterEach(async () => {\n  child.kill()\n%s})\n"
PY = "p = subprocess.Popen(['helper'])\np.terminate()\n%s"


def scan(name, text):
    """Return (exit code, warning lines) for one file in a fresh directory."""
    with tempfile.TemporaryDirectory() as d:
        with open(os.path.join(d, name), "w", encoding="utf-8") as fh:
            fh.write(text)
        code, lines = r.run_gate([d])
    return code, [line for line in lines if "UNAWAITED_HELPER" in line]


class Unawaited(unittest.TestCase):
    def test_signalled_and_not_awaited_warns_but_does_not_fail(self):
        for name, text, at in (("a.test.js", JS % "", ":3:"), ("a.spec.ts", JS % "", ":3:"),
                               ("test_a.py", PY % "", ":2:"), ("a_test.py", PY % "", ":2:"),
                               ("b.test.js", JS % "  // await once(child, 'exit')\n", ":3:"),
                               ("test_b.py", "p = subprocess.Popen(x)\nos.kill(p.pid, 9)\n", ":2:")):
            code, warns = scan(name, text)
            self.assertEqual(code, r.OK, name)
            self.assertEqual(len(warns), 1, name)
            self.assertIn(at, warns[0])

    def test_awaited_or_already_collected_passes(self):
        for name, text in (("a.test.js", JS % "  await once(child, 'exit')\n"),
                           ("b.test.js", "const child = spawn('x')\nconst gone = new Promise(r => child.once('close', r))\nchild.kill()\nawait gone\n"),
                           ("c.test.js", JS % "  await waitForExit(child)\n"),
                           ("d.test.ts", "const sub = execa('x')\nsub.kill()\nawait sub\n"),
                           ("test_a.py", PY % "p.wait(timeout=5)\n"),
                           ("test_b.py", PY % "await p.communicate()\n"),
                           ("test_c.py", "self.p = Popen(x)\nself.addCleanup(self.p.wait)\nself.p.kill()\n")):
            self.assertEqual(scan(name, text), (r.OK, []), name)

    def test_a_long_word_in_a_test_file_does_not_slow_the_lint_down(self):
        start = time.process_time()
        for name in ("test_a.py", "a.test.js"):
            self.assertEqual(scan(name, "BLOB = '%s'\n" % ("ab" * 12000)), (r.OK, []), name)
        self.assertLess(time.process_time() - start, 2)

    def test_a_process_the_file_did_not_start_is_never_counted(self):
        for name, text in (("a.test.js", "process.kill(otherPid)\nserver.kill()\n"),
                           ("test_a.py", "os.kill(pid, 9)\nfake.terminate()\n"),
                           ("helper.js", JS % ""),  # not a test file
                           ("b.test.js", JS.replace("child.kill()", "child.kill() // reaper-lint: allow fake child") % "")):
            self.assertEqual(scan(name, text)[1], [], name)


if __name__ == "__main__":
    unittest.main()
