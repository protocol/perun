#!/usr/bin/env python3
"""Every live semgrep rule test is run by CI and cannot skip there.

A test that calls semgrep carries the marker line; scripts/semgrep-live-tests.sh runs every marked file with
REQUIRE_SEMGREP=1. Checks: no unmarked test matches CALLS or CALLS_SH, the marked list never shrinks, the runner runs
all of it (.py and .sh), goes on after a failure, names each failing file and counts a skip as a failure, each marked test
fails when semgrep is not on PATH, and ci.yml holds no hand-written list.
Limit: the unmarked check reads source text for the forms in SAMPLES. A test that reaches semgrep through another script
(review_checks.sh, for one), through a variable or in any other form is not detected. Needs no semgrep."""
import concurrent.futures
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
RUNNER = SCRIPTS / "semgrep-live-tests.sh"
MARK = "# semgrep-live-test"
FLOOR = 35  # number of live tests today; raise it with a new one, never lower it
CALLS = re.compile(r"""which\(\s*['"](?:semgrep|opengrep)['"]|\bsemgrep_hits\b|(?<![\w\])])\[\s*['"](?:semgrep|opengrep)['"]\s*,"""
                   r"""|^\s*from test_(?:g1|semgrep)\w* import""", re.M)
CALLS_SH = re.compile(r"(?:^\s*|\$\(\s*|\b\w+=\S*[ \t]+)(?:semgrep|opengrep) (?:scan |test |-)|command -v (?:semgrep|opengrep)\b", re.M)
# (suffix, source line, detected)
SAMPLES = [
    (".py", "from test_semgrep_xss import scan", True),
    (".py", "if not shutil.which('semgrep'):", True),
    (".py", 'subprocess.run(["semgrep", "scan", "--config", cfg])', True),
    (".py", 'subprocess.run(["opengrep", "--config", cfg])', True),
    (".py", 'subprocess.run(["bash", "scripts/scan.sh"])', False),
    (".py", 'subprocess.run(["bash", "review_checks.sh"])', False),
    (".py", "subprocess.run([tool, '--config', cfg])", False),
    (".py", 'self.assertEqual(got["semgrep", "b.js"], row)', False),
    (".sh", "command -v semgrep || exit 0", True),
    (".sh", 'out=$(semgrep --config "$cfg" .)', True),
    (".sh", "X=1 semgrep scan .", True),
    (".sh", "semgrep test rules/", True),
    (".sh", "semgrep -c x .", True),
    (".sh", 'bash "$ROOT/scripts/review_checks.sh" --full', False),
]
for suffix, line, detected in SAMPLES:
    assert bool((CALLS_SH if suffix == ".sh" else CALLS).search(line)) is detected, (line, detected)
# not rule tests: class seeds and the real-hub smoke have their own CI steps; the other two only name a stub or a command string
ELSEWHERE = {"test_class_seeds.py", "test-review-checks-real-hub.sh", "test-review-checks-lease-policy.sh",
             "test_heavy_gate_scanners.py", Path(__file__).name}

tests = sorted(p for pat in ("test[_-]*.py", "test[_-]*.sh") for p in SCRIPTS.glob(pat))
text = {p: p.read_text(encoding="utf-8") for p in tests}
marked = [p for p in tests if MARK in text[p].splitlines()]
unmarked = [p.name for p in tests if (CALLS_SH if p.suffix == ".sh" else CALLS).search(text[p]) and p not in marked and p.name not in ELSEWHERE]
assert not unmarked, f"calls semgrep but has no '{MARK}' line: {unmarked}"
assert marked and len(marked) >= FLOOR, f"{len(marked)} marked live tests, expected at least {FLOOR}"

ci = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
assert not re.findall(r"scripts/test_(?:semgrep|g1)\w*\.py", ci), "ci.yml still names live tests by hand"
assert ci.count("bash scripts/semgrep-live-tests.sh") == 1, "ci.yml must call the runner exactly once"

with tempfile.TemporaryDirectory() as t:
    # the real list: a stub python3 records what it is asked to run and fails every file
    stub = Path(t, "bin", "python3")
    stub.parent.mkdir()
    stub.write_text('#!/bin/sh\necho "$2" >> "$RAN"\nexit 1\n')
    stub.chmod(0o755)
    env = dict(os.environ, PATH=f"{stub.parent}{os.pathsep}{os.environ['PATH']}", RAN=str(Path(t, "ran")))
    r = subprocess.run(["bash", str(RUNNER)], capture_output=True, text=True, env=env)
    ran = sorted(Path(x).name for x in Path(t, "ran").read_text().split())
    assert ran == [p.name for p in marked], ("runner and marked list differ", ran)
    failed = [x for x in r.stdout.splitlines() if x.startswith("FAILED ")]
    assert r.returncode == 1 and len(failed) == len(marked), (r.returncode, failed)
    # a shell test is run too, a passing list exits 0, an empty list fails
    d = Path(t, "d")
    d.mkdir()
    r = subprocess.run(["bash", str(RUNNER), str(d)], capture_output=True, text=True)
    assert r.returncode == 1, ("an empty list must fail", r.stdout)
    (d / "test-a.sh").write_text(f'{MARK}\n[ "$REQUIRE_SEMGREP" = 1 ] && echo ran-sh\n')
    r = subprocess.run(["bash", str(RUNNER), str(d)], capture_output=True, text=True)
    assert r.returncode == 0 and "ran-sh" in r.stdout, (r.returncode, r.stdout, r.stderr)
    # a test that skips and exits 0 is a failure, in both languages
    (d / "test_b.py").write_text(f"{MARK}\nimport unittest\n\n\nclass T(unittest.TestCase):\n    def test(self):\n"
                                 '        raise unittest.SkipTest("x")\n\n\nunittest.main()\n')
    (d / "test-c.sh").write_text(f'{MARK}\necho "SKIP: no tool"\n')
    (d / "test-d.sh").write_text(f'{MARK}\necho "x: SKIP live check"\n')
    r = subprocess.run(["bash", str(RUNNER), str(d)], capture_output=True, text=True)
    failed = sorted(Path(x.split(" ", 1)[1]).name for x in r.stdout.splitlines() if x.startswith("FAILED "))
    assert r.returncode == 1 and failed == ["test-c.sh", "test-d.sh", "test_b.py"], ("a skip must fail", r.returncode, r.stdout)

BARE = "/usr/bin:/bin"
assert not shutil.which("semgrep", path=BARE), "semgrep sits in a system directory; the no-semgrep check cannot run"


def silent_skip(p):
    """True when the test does not fail, naming REQUIRE_SEMGREP, without semgrep on PATH."""
    with tempfile.TemporaryDirectory() as h:
        r = subprocess.run(["bash", str(p)] if p.suffix == ".sh" else [sys.executable, "-I", str(p)], capture_output=True,
                           text=True, timeout=300, env={"PATH": BARE, "HOME": h, "TMPDIR": h, "REQUIRE_SEMGREP": "1"})
    return r.returncode == 0 or "REQUIRE_SEMGREP" not in r.stdout + r.stderr


with concurrent.futures.ThreadPoolExecutor() as ex:
    skipped = [p.name for p, bad in zip(marked, ex.map(silent_skip, marked)) if bad]
assert not skipped, f"without semgrep and with REQUIRE_SEMGREP=1, must exit nonzero and print REQUIRE_SEMGREP: {skipped}"
print(f"semgrep-live-wiring: OK ({len(marked)} live tests)")
