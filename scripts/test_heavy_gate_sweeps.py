#!/usr/bin/env python3
"""heavy_gate sees a heavy run behind shell keywords, gtimeout, `env -S`, and a loop or xargs over test scripts,
while a single test file (also in a loop) stays light. Text classification only; nothing here is executed."""
import os
import sys
import unittest
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / ".claude/skills/agentic-delivery/scripts"))
import heavy_gate as hg  # noqa: E402
os.environ.update(PERUN_GATE_CORES="4", PERUN_GATE_LOAD1="0")  # text is only classified; pinned so no host reading can matter

HEAVY = [
    "if true; then pytest; fi", "for i in 1 2; do npm ci; done", "if x; then echo; else cargo test; fi", "{ pytest; }", "! pytest",
    "gtimeout 60 pytest", "gtimeout -k 5 60 pytest", 'env -S "xargs pytest"', "env -S'pytest -x'", "env --split-string='npm ci'",
    'for f in scripts/ci-tests.d/*.sh; do bash -e "$f"; done',
    "for t in a b c; do bash -e scripts/ci-tests.d/$t.sh; done",
    'for f in scripts/test_*.py; do python3 "$f" & done; wait',
    "for f in tests/a.py tests/b.py tests/c.py; do python3 $f; done",
    "for f in $(ls scripts/test_*.py); do timeout 60 python3 $f; done",
    "ls scripts/ci-tests.d/*.sh | xargs -P8 -n1 bash -e",
    "find scripts -name 'test_*.py' | xargs -n1 -P4 python3",
]
LIGHT = [
    "bash -e scripts/ci-tests.d/x.sh", "python3 scripts/test_x.py", "if true; then python3 scripts/test_x.py; fi",
    "gtimeout 60 bash -e scripts/ci-tests.d/x.sh", 'env -S "python3 scripts/test_x.py"', "if true; then pytest tests/test_a.py; fi",
    "for i in 1 2 3; do bash -e scripts/ci-tests.d/x.sh; done",
    "for t in a b; do bash -e scripts/ci-tests.d/$t.sh; done",
    'for t in a b c; do echo "$t bash -e scripts/ci-tests.d/$t.sh"; done',
    "for f in scripts/test_*.py; do wc -l $f; done",
    'for f in docs/*.md; do bash scripts/lint.sh "$f"; done',
    "ls scripts/test_*.py | xargs -n1 wc -l", "echo scripts/test_a.py | xargs python3",
    "tr '\\n' '\\0' < list | xargs -0 -n1 -P5 bash -c \"$ONE\" _", 'git commit -m "then pytest"', "echo then pytest",
]


class Sweeps(unittest.TestCase):
    def test_heavy(self):
        for cmd in HEAVY:
            with self.subTest(cmd=cmd):
                self.assertTrue(hg.is_heavy(cmd, hg.DEFAULT_PATTERNS))

    def test_light(self):
        for cmd in LIGHT:
            with self.subTest(cmd=cmd):
                self.assertFalse(hg.is_heavy(cmd, hg.DEFAULT_PATTERNS))


if __name__ == "__main__":
    unittest.main()
