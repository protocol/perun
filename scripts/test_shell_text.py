#!/usr/bin/env python3
"""Tests: the hooks that judge a shell command read its text the way the shell does (shell_text.py).

The case texts are only handed to the hooks. The random texts also run in bash, where `git` is a function that writes down its words: each one
that really hands git a skipped hook must be refused. No real git runs.
"""
import contextlib
import io
import json
import os
import random
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

SC = Path(__file__).resolve().parent.parent / ".claude/skills/agentic-delivery/scripts"
sys.path.insert(0, str(SC))
import bypass_guard as bg  # noqa: E402
import comms_guard as cg  # noqa: E402
import destructive_guard_core as core  # noqa: E402
import finding_guard as fg  # noqa: E402
import heavy_gate as hg  # noqa: E402
import lane_cwd_guard as lg  # noqa: E402

SKIP, FORCE = "git commit --no-verify -m x", "git push --force origin main"
# Places where one of the two guards lost the command in {}, and near neighbours of such places.
HIDES = ["echo a#b; {}", "echo $#; {}", "echo ${{x%% #*}}; {}", "echo a # it's\n{}", '# say "x\n{}', "echo a # ends with \\\n{}", 'echo a\\\\\n# say "x\n{}', "echo a\\\n#b; {}", "echo a\\ #b; {}",
         "(#it's\n{}\n)", "(#1) it's\n{}\n)", "ls *(#i)a; {}", "ls *(#qN); {}", "ls (#i)a*; {}", "echo `echo 'a'` `# it's`; {}", "echo `ls `#b; {}; echo `ls`", "echo $(#one) it's\n{}\n)", "a=(#1) it's\nx)\n{}", "env -P /bin {}", "env -a x {}", "xargs --max-lines {}", "cat > f <<'E'\nDon't\nE\n{}", "cat > f <<E\nE\n{}\ncat > g <<E\nx\nE", "cat > f <<'E' \\\n && {}\nDon't\nE", "cat <<\\E\nit's\nE\n{}\ncat <<\\E\nit's\nE", "cat <<<'E'\n{}\ncat <<E\nx\nE", "echo a\\\\; {}", "if true; then {}; fi", "for i in a b; do {}; done", "{{ {}; }}", "! {}", "timeout -k 5 60 {}", "gtimeout 60 {}", "eval '{}'",
         "bash -lc '{}'", "env -S '{}'", "\\\n{}", "{}\\\n;", "{}; echo 'no end"]
HARMLESS = ["git log # {}", "git commit -m 'say {}'", "echo '{}'", "ls # it's {}", "git status \\\n # {}", "git commit -m x `# {} here`"]

FLAG = "--no-verify"
GITS = [f"git commit {FLAG} -m x", f"git push {FLAG}", "git commit -n -m x", "HUSKY=0 git push", f"git commit -m fix#12 {FLAG}", f"git commit -m fix\\ #12 {FLAG}", f"git commit \\\n {FLAG} -m x",
        f"git commit -m 'a # b' {FLAG}", f"git commit -m a\\\n#b {FLAG}", "git status", f"git commit -m 'say {FLAG}'", f"git log # {FLAG}"]
OTHER = ["echo a#b", "echo $#", "echo ${x#y}", "x='a b'", "echo \\#", "echo 'it'\\''s'", "echo a\\\\", "echo $((1<<2))", "cat <<< a", "export HUSKY=0", "export HUSKY=1"]
HERE = ["cat <<E\nDon't\nE", "cat <<'E'\nDon't # x\nE", "cat <<-E\n\tit's\n\tE", "cat <<\\E\nit's\nE", "cat <<E <<F\na'\nE\nb\nF", "cat <<E\n\\\nE"]
NOTE = ["# note", "# it's", '# say "x', "# a \\", "# a \\\\", "#x", "# <<E", "## x '"]
WRAP = ["if true; then {}; fi", "for i in 1; do {}; done", "{{ {}; }}", "! {}", "( {} )", "until {}; do break; done", "case a in a) {};; esac", "(#it's\n{}\n)", "(# say \"x\n{}\n)", "f() {{ {}; }}; f", " \\\n {}", "time {}", "x=$({})", "if true\nthen # why\n{}\nfi"]
END = ["; ", "\n", " && ", " || ", " | ", " & ", "\n\n", " \\\n; ", "\\\n; "]
SHELL = r'''
git() { G=$((G+1)); [ $G -gt 40 ] && exit; printf '%s\x1f' "$N" "${HUSKY-}" "$@" >> log; printf '\x1e' >> log; }
N=0
while IFS= read -r -d '' t; do G=0; ( eval "$t" ) </dev/null >/dev/null 2>&1; N=$((N+1)); done < texts
'''


def random_text(r):
    """One to four commands with comments, continued lines, here-documents and shell words around them."""
    out = []
    for _ in range(r.randint(1, 4)):
        if r.random() < .2:
            out.append(r.choice(HERE) + "\n")
            continue
        c = r.choice(GITS) if r.random() < .6 else r.choice(OTHER)
        while r.random() < .3:
            c = r.choice(WRAP).format(c + "\n" if "#" in c else c)
        out.append(c + (r.choice([" ", " \\\n", ";", "\n"]) + r.choice(NOTE) + "\n" if r.random() < .35 else "") + r.choice(END))
    return "".join(out)


def judged(guard, text):
    """What `guard` says about `text`, without its notes on stderr."""
    with contextlib.redirect_stderr(io.StringIO()):
        return guard(text)


class ShellText(unittest.TestCase):
    def test_nothing_hides_a_command(self):
        for h in HIDES:
            with self.subTest(h):
                self.assertTrue(judged(bg.bypass, h.format(SKIP)))
                self.assertTrue(judged(core.check, h.format(FORCE)))

    def test_skipped_hook_behind_a_launcher_or_many_end_lines(self):
        for h in ["op run -- \\\n  {}", "bash -rcfile /dev/null -c '{}'", "cat <<E\n" + "E\n" * 1100 + "{}", "x=$(cat <<'E'\n{}\nE\n)\neval \"$x\"\ncat <<F\nit isn't\nF"]:
            with self.subTest(h[:40]):
                self.assertTrue(judged(bg.bypass, h.format(SKIP)))
        self.assertFalse(judged(bg.bypass, "git config core.hooksPath \\\n || echo none"))

    def test_text_in_comments_and_quotes_passes(self):
        for h in HARMLESS:
            with self.subTest(h):
                self.assertFalse(judged(bg.bypass, h.format(SKIP)))
                self.assertFalse(judged(core.check, h.format(FORCE)))

    def test_heavy_command_after_a_comment_or_a_continued_line(self):
        for text, heavy in [("ls # it's\npytest", True), ("echo a#b; pytest", True), ("nice \\\n pytest", True), ("pytest `# don't`", True), ("pytest`# don't`", True), ("cat <<E \\\n && pytest\nx\nE", True), ("ls # pytest", False), ("cat <<E\npytest\nE", False)]:
            self.assertEqual(bool(hg.is_heavy(text, hg.heavy_patterns())), heavy, text)

    def test_lane_guard_reads_on_after_a_here_document(self):
        self.assertEqual(lg.bash_targets("cat > f <<'E'\nDon't\nE\ngit add -A", "/w"), ["/w"])
        self.assertEqual(lg.bash_targets("ls # it's\ngit add -A", "/w"), ["/w"])
        self.assertEqual(lg.bash_targets("ls # git add -A", "/w"), [])
        self.assertEqual(lg.bash_targets("git add -A `# don't`", "/w"), ["/w"])
        self.assertEqual(lg.bash_targets("git add -A <<!\nDon't\n!", "/w"), ["/w"])

    def test_an_empty_here_document_ends_at_once(self):
        text = "cat > f <<E\nE\ngh issue create --title x --body y\ncat > g <<E\nx\nE"
        self.assertEqual(fg.verdict(text)[0], 2)
        self.assertEqual([h[3] for h in cg._heredocs(text)], ["", "x"])

    def test_lane_guard_steps_over_shell_words_and_wrappers(self):
        for h in ["if true; then {}; fi", "for i in a b; do {}; done", "gtimeout -k 5 60 {}", "env -i A=1 {}", "{{ {}; }}", "A=1 {}"]:
            self.assertEqual(lg.bash_targets("cd /m; " + h.format("git -C r add -A"), "/w"), ["/m/r"], h)
        self.assertEqual(lg.bash_targets("if cd /m; then git add -A; fi", "/w"), ["/m"])
        self.assertEqual(lg.bash_targets("op run -- \\\n git add -A", "/w"), ["/w"])

    def test_lane_guard_stays_when_the_folder_behind_then_is_gone(self):
        with tempfile.TemporaryDirectory() as d:
            for folder, base in [(d, d), (d + "/gone", "/w")]:
                self.assertEqual(lg.bash_targets(f"if [ -d {folder} ]; then cd {folder}; fi; git add -A", "/w"), [base])

    def test_the_hook_finds_its_reader_from_any_folder(self):
        with tempfile.TemporaryDirectory() as d:
            for text, rc in [("ls # it's\n" + SKIP, 2), ("git status", 0)]:
                p = subprocess.run([sys.executable, "-E", str(SC / "bypass_guard.py")], input=json.dumps({"tool_name": "Bash", "tool_input": {"command": text}}), cwd=d, capture_output=True, text=True)
                self.assertEqual(p.returncode, rc, p.stderr)

    def test_a_guard_that_fails_refuses_and_half_a_cache_file_heals(self):
        def run(guard, folder=SC, text="git status"):
            return subprocess.run([sys.executable, "-E", "-X", f"pycache_prefix={cache}", str(Path(folder, guard))], input=json.dumps({"tool_name": "Bash", "tool_input": {"command": text}}), capture_output=True, text=True)
        with tempfile.TemporaryDirectory() as d, tempfile.TemporaryDirectory() as cache:
            for f in ("bypass_guard.py", "destructive_guard.py", "destructive_guard_core.py"):
                shutil.copy(SC / f, d)
            for guard in ("bypass_guard.py", "destructive_guard.py"):
                with self.subTest(guard):
                    p = run(guard, d)
                    self.assertEqual(p.returncode, 2, p.stderr)
                    self.assertRegex(p.stderr, r"^Blocked: .*shell_text\.py beside it.*install\.sh in a terminal")
            self.assertEqual(run("bypass_guard.py", text="eval " * 3000 + SKIP).returncode, 2)  # too deep for Python
            for p in Path(cache).rglob("shell_text.*.pyc"):
                os.truncate(p, p.stat().st_size // 2)
            self.assertEqual([run(g).returncode for g in ("bypass_guard.py", "destructive_guard.py", "bypass_guard.py")], [2, 0, 0])

    def test_long_texts_do_not_slow_it_down(self):
        start = time.monotonic()
        self.assertTrue(judged(bg.bypass, "\n" * 60000 + SKIP))
        self.assertTrue(judged(bg.bypass, "(#" * 40000 + ")\n" + SKIP))
        self.assertLess(time.monotonic() - start, 4)

    def test_what_bash_really_runs_is_refused(self):
        r = random.Random(299)
        texts = [random_text(r) for _ in range(300)]
        with tempfile.TemporaryDirectory() as d:
            Path(d, "texts").write_bytes(b"".join(t.encode() + b"\0" for t in texts))
            subprocess.run(["bash", "--norc", "--noprofile", "-c", SHELL], cwd=d, env={"PATH": os.environ["PATH"], "HOME": d}, stdin=subprocess.DEVNULL, timeout=100)
            calls = [c.split("\x1f")[:-1] for c in Path(d, "log").read_text().split("\x1e") if c]
        skipped = set()
        for n, husky, *words in calls:
            why, gated = bg._git(words)
            if why or gated and husky == "0":
                skipped.add(int(n))
        self.assertGreater(len(skipped), 100)
        self.assertEqual([texts[n] for n in sorted(skipped) if not judged(bg.bypass, texts[n])], [])


if __name__ == "__main__":
    unittest.main()
