#!/usr/bin/env python3
"""destructive_guard warns (never blocks) when a recursive search writes its result into a folder it searches.

The guard only reads the command string; no command below is executed, and the searched folder must stay unchanged."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

GUARD = Path(__file__).resolve().parent.parent / ".claude/skills/agentic-delivery/scripts/destructive_guard.py"

WARN = [
    "grep -r TODO . > out.txt",
    "grep -rn 'rm -rf' docs/ > docs/hits.txt",
    "grep -R foo . >> notes/out.log",
    "grep --recursive -e foo src | tee src/out.txt",
    "grep -rn foo . | tee -a out.txt",
    "grep -rn foo . 2>/dev/null | grep -v node_modules > found.txt",
    "rg TODO | tee todo.txt",
    "rg -n 'a|b' src | grep -v x > src/report.txt",
    "grep -r foo /tmp/claude-{uid} > $TMPDIR/out",
    "cd $TMPDIR && grep -r foo . > out",
    "grep -r foo \"$TMPDIR\" > \"${TMPDIR}/out\"",
    "grep -r foo /private/tmp/claude-{uid} > /tmp/claude-{uid}/out",
    "ugrep -r foo . > out",
    "find . -name '*.txt' -exec grep foo {} \\; > all.txt",
    "find logs -type f -exec grep -H ERROR {} + >> logs/errors.log",
    "cd {d}/sub && grep -r foo . > out.txt",
    "cd sub && grep -r foo {d} > out.txt",
    "grep -r foo {d} 1> {d}/out.txt",
    "grep -r foo . &> out.txt",
    "timeout 60 grep -r foo . > out.txt",
    "echo start; grep -rIn foo --exclude='*.log' . > out.txt",
    "grep -rnw . -e foo > out.txt",
    "grep -r foo . > out.txt 2> 'err log.txt'",
    "cd /elsewhere && grep -r foo . > /elsewhere/out.txt",
]

QUIET = [
    "grep -rn 'rm -rf' docs/",
    "grep -r foo . > /dev/null",
    "grep -r foo . > /tmp/elsewhere/out.txt",
    "grep -r foo src > out.txt",
    "grep -r foo . > ../out.txt",
    "grep foo a.txt > out.txt",
    "grep -r foo . --exclude=out.txt > out.txt",
    "grep -r foo . --exclude='*.txt' > out.txt",
    "grep -r foo . --exclude-dir=logs > logs/out.txt",
    "grep -r --include='*.py' foo . > out.txt",
    "rg foo > out.txt",
    "rg -n 'a|b' src > src/report.txt",
    "rg foo -g '!out.txt' | tee out.txt",
    "rg foo -g '!logs/**' | tee logs/out.txt",
    "rg foo -g '*.py' | tee out.txt",
    "rg -t py foo . | tee out.txt",
    "rg --files . | tee files.txt",
    "rg foo | tee .hits",
    "git grep -n foo > out.txt",
    "find . -name x",
    "find . -name '*.py' -exec grep foo {} \\; > out.txt",
    "find . ! -name out.txt -exec grep foo {} \\; > out.txt",
    "find . -exec grep -l foo {} \\; > names.txt",
    "grep -rl foo . > names.txt",
    "grep -rc foo . > counts.txt",
    "grep -r foo . | head -c 100000000 > out.txt",
    "grep -r foo . | sort | uniq > out.txt",
    "grep -r foo . | wc -l > n.txt",
    "grep -r foo . 2>errors.txt",
    "grep -r foo . >&2",
    "grep -r \">\" src/",
    "grep -r 'a > out.txt' .",
    "grep -r foo . > \"$TMPDIR/out.txt\"",
    "grep -r foo . > \"$OUT/out.txt\"",
    "TMPDIR=/x grep -r foo . > $TMPDIR/out",
    "grep -r foo . ; echo done > out.txt",
    "cd sub && grep -r foo . > ../out.txt",
    "(cd sub && ls) && grep -r foo sub > out.txt",
    "cat log | rg foo > out.txt",
    "echo 'grep -r foo . > out.txt'",
    "cd /elsewhere && grep -r foo . > /nonexistent/project/out.txt",
    "grep -r foo . --exclude={out.txt,b.txt} > out.txt",
    "grep -r foo . --exclude-dir={.git,tmp} > tmp/out.txt",
    "grep -r foo . | grep -vc bar > n.txt",
    "grep -r foo . | grep -m1 bar > first.txt",
    "grep -r foo / > /dev/null",
    "rg foo -g 'src/**' | tee out.txt",
    "git commit -F - <<'EOF'\ngrep -r foo . > out.txt\nEOF",
    "grep -r foo . > out.txt 'unclosed",
]


class SearchIntoItself(unittest.TestCase):
    def run_guard(self, cmd, cwd):
        p = subprocess.run([sys.executable, str(GUARD)], capture_output=True, text=True, timeout=30,
                           env={**os.environ, "TMPDIR": "/nonexistent/hook-tmp"},
                           input=json.dumps({"tool_name": "Bash", "tool_input": {"command": cmd}, "cwd": cwd}))
        self.assertEqual(p.returncode, 0, f"{cmd}: {p.stderr}")
        self.assertNotIn("Traceback", p.stderr, cmd)
        return p.stdout

    def test_warns_and_quiet(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "sub").mkdir()
            before = sorted(Path(d).rglob("*"))
            for cmd in WARN:
                with self.subTest(warn=cmd):
                    out = self.run_guard(cmd.replace("{d}", d).replace("{uid}", str(os.getuid())), d)
                    self.assertIn("which it searches", out)
                    self.assertNotIn("permissionDecision", out)
            for cmd in QUIET:
                with self.subTest(quiet=cmd):
                    self.assertNotIn("which it searches", self.run_guard(cmd, "/nonexistent/project"))
            self.assertEqual(sorted(Path(d).rglob("*")), before)


if __name__ == "__main__":
    unittest.main()
