#!/usr/bin/env python3
"""agent_workflow_injection.py on agent start files: each file kind with its safe twin, and one run through review_checks.sh. Offline, temp folders."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SK = ROOT / ".claude/skills/deep-code-review/scripts"
sys.path.insert(0, str(SK))
import agent_workflow_injection as aw  # noqa: E402

U, N = "agent-file-untrusted-input", "agent-file-no-tool-list"
ASK = "Run gh issue view $1 --comments and fix what it asks for\n"
READ_HEAD = "---\nallowed-tools: Read, Grep, Bash(gh issue view:*)\n---\n"
NIGHTLY = "#!/bin/sh\n" + "\n" * 12 + 'gh pr diff 7 | claude -p "fix it" --dangerously-skip-permissions\n'
BAD = 'gh pr diff 7 | claude -p "fix it" --dangerously-skip-permissions'
GOOD = 'gh pr diff 7 | claude -p "explain it" --allowedTools "Read,Grep"'
PLIST = ("<plist><dict>\n<key>ProgramArguments</key>\n<array><string>claude</string><string>-p</string>\n"
         "<string>run gh issue list and fix the first one</string><string>{flag}</string></array>\n"
         "<key>StartInterval</key><integer>600</integer>\n</dict></plist>\n")
CRONJOB = ("apiVersion: batch/v1\nkind: CronJob\nspec:\n  schedule: '0 1 * * *'\n  jobTemplate:\n    spec:\n      containers:\n        - name: a\n"
           "          command: [\"claude\", \"-p\", \"run gh issue list and fix\", \"{flag}\", \"{value}\"]\n")
PY = 'import subprocess\nd = subprocess.run(["gh", "pr", "diff", "7"], capture_output=True).stdout\nsubprocess.run(["claude", "-p", "review", "{flag}", "{value}"], input=d)\n'
JS = 'const d = execSync("gh pr diff 7");\nspawn("codex", ["exec", "{flag}", "{value}", "fix it"], {{ input: d }});\n'

# path -> (vulnerable text, expected rule, safe twin)
CASES = {
    ".claude/commands/triage.md": (ASK, N, READ_HEAD + ASK),
    ".claude/agents/fixer.md": ("---\nname: fixer\ntools: Read, Bash\n---\n" + ASK, U, "---\nname: fixer\ntools:\n  - Read\n  - Grep\n---\n" + ASK),
    ".claude/routines/daily.md": ("Read the inbox e-mails and answer them, then git push.\n", U, "---\ntools: []\n---\nRead the inbox e-mails.\n"),
    ".cursor/commands/triage.md": (ASK, N, "Explain what $ARGUMENTS means.\n"),
    "plug/commands/triage.md": (ASK, N, READ_HEAD + ASK),
    "crontab": ('0 3 * * * gh issue list | claude -p "fix" --dangerously-skip-permissions\n', U, '0 3 * * * gh issue list | claude -p "sum up" --tools ""\n'),
    "etc/cron.d/agent": ('@daily bot gh pr diff 1 | claude -p "fix" --yolo\n', U, '@daily bot gh pr diff 1 | claude -p "read" --tools Read\n'),
    "job.plist": (PLIST.format(flag="--dangerously-skip-permissions"), U, PLIST.format(flag="--allowedTools=Read")),
    "job.service": ("[Service]\nExecStart=/usr/bin/claude -p 'run gh issue list and fix' --dangerously-skip-permissions\n", U,
                    "[Service]\nExecStart=/usr/bin/claude -p 'run gh issue list' --allowedTools Read\n"),
    "k8s.yaml": (CRONJOB.format(flag="--permission-mode", value="bypassPermissions"), U, CRONJOB.format(flag="--allowedTools", value="Read")),
    "tools/nightly.sh": (NIGHTLY, U, NIGHTLY.replace("--dangerously-skip-permissions", '--allowedTools "Read,Grep"')),
    "tools/review.py": (PY.format(flag="--permission-mode", value="bypassPermissions"), U, PY.format(flag="--tools", value="")),
    "tools/fix.mjs": (JS.format(flag="--full-auto", value=""), U, JS.format(flag="--sandbox", value="read-only")),
    "Makefile": ("fix:\n\t@" + BAD + "\n", U, "fix:\n\t@" + GOOD + "\n"),
    "package.json": (json.dumps({"scripts": {"fix": BAD}}, indent=1), U, json.dumps({"scripts": {"fix": GOOD}}, indent=1)),
    "bin/push.sh": ('gh pr view 7 | claude -p "fix it"\ngit push\n', U, 'gh pr view 7 | claude -p "sum up" --disallowedTools Bash,Write,Edit\n'),
}
QUIET = {
    "help.sh": "# gh pr diff 7 | claude -p x --yolo\necho 'run: gh pr diff 7 | claude -p x --yolo'\n",
    "help.py": '"""gh pr diff 7; run claude -p x --yolo"""\nimport argparse\nargparse.ArgumentParser(description="gh pr diff, then claude -p x --yolo")\n',
    "help.js": '// spawn("claude", ["-p", "gh pr diff"])\n/*\n * execSync("claude -p x --yolo; gh pr diff 1")\n */\n',
    "docs/howto.md": "```\ngh pr diff 7 | claude -p x --dangerously-skip-permissions\n```\n",
    "commands/loose.md": ASK,  # no .claude-plugin folder beside it
    "no_others.sh": 'claude -p "tidy the code" --dangerously-skip-permissions\n',
    "idle.service": "[Service]\nExecStart=/usr/bin/claude -p 'gh issue list' --yolo\n",  # no timer
}


def put(root, name, text):
    p = Path(root, name)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text)


class T(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(d.name)
        put(".", "plug/.claude-plugin/plugin.json", "{}")
        put(".", "job.timer", "[Timer]\nOnCalendar=daily\n")

    def test_kinds_and_safe_twins(self):
        for path, (bad, rule, good) in CASES.items():
            with self.subTest(path):
                put(".", path, bad)
                self.assertEqual([(r[0], r[2]) for r in aw.check(path)], [(path, rule)])
                self.assertTrue(aw.check(path, relevant=True))
                put(".", path, good)
                self.assertEqual(aw.check(path), [])

    def test_quiet(self):
        for path, text in QUIET.items():
            with self.subTest(path):
                put(".", path, text)
                self.assertEqual(aw.check(path), [])

    def test_messages(self):
        put(".", "tools/nightly.sh", NIGHTLY)
        put(".", ".claude/commands/triage.md", "---\ndescription: triage\n---\n\n\n" + ASK)
        self.assertEqual(aw.check("tools/nightly.sh"), [(
            "tools/nightly.sh", 14, U, "the agent started here reads text that others write (gh pr diff, line 14) and may run any command "
            "(--dangerously-skip-permissions, line 14), so a comment can steer it. Give it a list of reading tools and do the writing in a second "
            "step that never sees that text.")])
        self.assertEqual(aw.check(".claude/commands/triage.md"), [(
            ".claude/commands/triage.md", 1, N, "this command reads text that others write (gh issue view, line 6) and names no tools, "
            "so it runs with all rights of the person who starts it.")])

    def test_not_checked(self):
        put(".", "big.sh", "#" * (aw.MAX_BYTES + 1))
        put(".", "broken.py", "claude = (\n")
        for path in ("big.sh", "broken.py", "gone.sh"):
            with self.subTest(path):
                self.assertEqual([r[2] for r in aw.check(path)], ["not-checked"])
                self.assertTrue(aw.check(path, relevant=True))

    def test_slow_or_failing_filter(self):
        """A filter that fails or runs out of time leaves every changed file to the time-boxed scan."""
        src = (SK / "review_checks.sh").read_text()
        line = next(x for x in src.splitlines() if "--relevant <<<" in x)
        self.assertIn("tlim python3", line)
        put(".", "f.sh", 'ai=x; touch x; wf=all; tlim() { return 124; }; changed() { echo workflows; }\n' + line + '\necho "$wf"\n')
        self.assertEqual(subprocess.run(["bash", "f.sh"], capture_output=True, text=True).stdout, "all\n")

    def rules(self, path, text):
        put(".", path, text)
        return [r[2] for r in aw.check(path)]

    def test_prompt_over_several_lines(self):
        safe = 'gh pr diff 7 | claude -p "Explain.\nShort." --allowedTools "Read,Grep"\n'
        self.assertEqual(self.rules("a.sh", safe), [])
        self.assertEqual(self.rules("b.sh", safe.replace("Read,Grep", "Bash")), [U])
        job = CRONJOB.format(flag="--yolo", value="x").replace("spec:\n", "description: don't stop\nspec:\n", 1)
        self.assertEqual(self.rules("c.yaml", job), [U])  # an apostrophe in a word opens no quote

    def test_argument_lists_in_schedules(self):
        head = "kind: CronJob\nspec:\n  containers:\n    - name: a\n      command:"
        ask = "gh issue list | claude -p x --yolo"
        self.assertEqual(self.rules("a.yaml", head + "\n        - claude\n        - -p\n        - run gh issue list\n"), [N])
        self.assertEqual(self.rules("b.yaml", head + f' ["/bin/sh", "-c", "{ask}"]\n'), [U])
        args = "".join(f"<string>{x}</string>" for x in ("/bin/sh", "-c", "claude -p 'gh issue list' --yolo"))
        plist = f"<key>ProgramArguments</key>\n<array>{args}</array>\n<key>StartInterval</key><integer>9</integer>\n"
        self.assertEqual(self.rules("c.plist", plist), [U])

    def test_starts_after_shell_words(self):
        for i, start in enumerate(("if ", "if ! ", "while ", "npx ", "npx -y @anthropic-ai/", "sudo ", "timeout -k 5 600 ")):
            name = "claude-code" if start.endswith("/") else "claude"
            with self.subTest(start):
                self.assertEqual(self.rules(f"{i}.sh", f'gh pr diff 7\n{start}{name} -p "x" --yolo\n'), [U])

    def test_start_after_a_quoted_here_document_word(self):
        for i, word in enumerate(("'EOF'", '"EOF"')):
            with self.subTest(word):
                self.assertEqual(self.rules(f"{i}.sh", f"cat > n.txt <<{word}\nhello\nEOF\n{BAD}\n"), [U])
        self.assertEqual(self.rules("s.sh", f"cat > n.txt <<'EOF'\n{BAD}\nEOF\n"), [])

    def test_start_after_quotes_inside_quotes(self):
        for i, before in enumerate(('v="$(grep -o \'"tag": "[^"]*"\' r.json)"', 'n="$(echo "$x" | tr -d \'"\')"', 'y="$(cat <<EOF\nhello\nEOF\n)"')):
            with self.subTest(before):
                self.assertEqual(self.rules(f"{i}.sh", before + "\n" + BAD + "\n"), [U])
        safe = 'gh pr diff 7 | claude -p "$(cat <<\'EOF\'\nAnswer "ok" or "bad", don\'t edit.\nEOF\n)" --allowedTools "Read,Grep"\n'
        self.assertEqual(self.rules("s.sh", safe), [])

    def test_every_tool_after_the_flag(self):
        start = 'gh pr diff 7 | claude -p "x" --allowedTools '
        self.assertEqual(self.rules("a.sh", start + "Read Grep\n"), [])
        self.assertEqual(self.rules("b.sh", start + 'Read Grep Bash\n'), [U])
        self.assertEqual(self.rules("c.sh", start + '"Read" "Bash(git push:*)"\n'), [U])
        self.assertEqual(self.rules("d.py", PY.replace('"{flag}", "{value}"', '"--allowedTools", "Read", "Edit"')), [U])

    def test_negation_ends_at_a_comma(self):
        cmd = ".claude/commands/n.md"
        self.assertEqual(self.rules(cmd, "If no number is given, run gh issue list and fix it\n"), [N])
        self.assertEqual(self.rules(cmd, "Do not run gh issue list here\n"), [])

    def test_curl_that_reads_nothing(self):
        start = 'claude -p "tidy" --yolo\n'
        for i, line in enumerate(("curl -X POST -d done https://example.com/h", "curl https://example.com/p > /dev/null",
                                  "curl -s https://example.com/i | bash")):
            with self.subTest(line):
                self.assertEqual(self.rules(f"{i}.sh", start + line + "\n"), [])
        self.assertEqual(self.rules("r.sh", start + "curl -s https://example.com/issues\n"), [U])

    def test_python_names_per_function(self):
        fn = 'def {}():\n    cmd = ["claude", "-p", "gh pr diff", {}]\n    subprocess.run(cmd)\n'
        text = fn.format("a", '"--yolo"') + fn.format("b", '"--tools", ""')
        self.assertIn(U, self.rules("a.py", text))

    def test_small_cases(self):
        self.assertEqual(self.rules(".claude/commands/b.md", "\ufeff" + READ_HEAD + ASK), [])
        self.assertEqual(self.rules(".claude/commands/p.md", "---\ntools: Read, Bash(python3:*)\n---\n" + ASK), [U])

    def test_sweep_goes_on_past_a_code_file_over_the_size_limit(self):
        """The real audit_sweep.py and hub, with no external scanner on PATH."""
        put("repo", "src/routes.gen.ts", "export const r = 1;\n" * 60_000)
        g = lambda *a: subprocess.run(["git", "-C", "repo", "-c", "user.email=t@example.com", "-c", "user.name=t", *a], check=True, capture_output=True, text=True).stdout  # noqa: E731
        g("init", "-q")
        g("add", ".")
        g("commit", "-q", "-m", "code")
        env = dict(os.environ, PATH="/usr/bin:/bin", HOME=os.getcwd(), TMPDIR=os.getcwd(), PERUN_HEAVY_DIR=os.path.abspath("heavy"), REVIEW_SEMGREP_REGISTRY="0")
        env.pop("AUDIT_SWEEP_CHECKS", None)
        sweep = lambda: subprocess.run([sys.executable, str(SK / "audit_sweep.py"), "--local", "repo", "--state", "s.json"], env=env, capture_output=True, text=True)  # noqa: E731
        first = sweep()
        self.assertEqual(first.returncode, 0, first.stdout + first.stderr[-800:])
        self.assertIn("ENVGAP\tsrc/routes.gen.ts", first.stdout)
        self.assertIn(g("rev-parse", "HEAD").strip(), Path("s.json").read_text())
        second = sweep()
        self.assertEqual(second.returncode, 0, second.stdout + second.stderr[-800:])
        self.assertNotIn("src/routes.gen.ts", second.stdout)

    def test_cronjob_command_and_args(self):
        head = "kind: CronJob\nspec:\n  containers:\n    - name: a\n      command:"
        ask = "run gh issue list and fix"
        for i, body in enumerate((
                f' ["claude"]\n      args: ["-p", "{ask}", "--dangerously-skip-permissions"]\n',
                f"\n        - claude\n      args:\n        - -p\n        - {ask}\n        - --dangerously-skip-permissions\n",
                ' ["/bin/sh", "-c"]\n      args: ["gh issue list | claude -p x --yolo"]\n',
                "\n        - /bin/sh\n        - -c\n        - gh issue list | claude -p x --yolo\n")):
            with self.subTest(body):
                self.assertEqual(self.rules(f"{i}.yaml", head + body), [U])  # one row per start

    def test_sending_is_not_reading(self):
        start = 'claude -p "tidy" --yolo\n'
        url, api = "https://example.com/h", "gh api repos/o/r/issues/7/comments"
        for i, line in enumerate((f"curl -fsS -o /dev/null {url}", f"curl --request POST {url}", f'curl -s {url} \\\n  -d "{{}}"',
                                  f'{api} -f body="$R"', f'{api} -X POST -f body="$R"')):
            with self.subTest(line):
                self.assertEqual(self.rules(f"{i}.sh", start + line + "\n"), [])
        self.assertEqual(self.rules("r.sh", start + api + "\n"), [U])

    def test_web_pages_and_a_command_on_the_next_line(self):
        run = 'subprocess.run(["claude", "-p", "sum up", "--dangerously-skip-permissions"], input=d)\n'
        url = '"https://example.com/p"'
        self.assertEqual(self.rules("a.py", f"d = requests.get({url}).text\n" + run), [U])
        self.assertEqual(self.rules("b.py", f"d = urlopen({url}).read()\n" + run), [U])
        self.assertEqual(self.rules("c.mjs", f'const d = await fetch({url});\nspawn("claude", ["-p", "sum up", "--dangerously-skip-permissions"], {{ input: d }});\n'), [U])
        self.assertEqual(self.rules("d.mjs", "execSync(\n  'gh pr diff 7 | claude -p x --dangerously-skip-permissions',\n);\n"), [U])

    def test_start_after_a_comment_shift_or_escaped_word(self):
        for i, before in enumerate(('v="$(count # all\n)"', "n=$((1<<K))", "cat > n.txt <<\\EOF\nsay \"hi\nEOF")):
            with self.subTest(before):
                self.assertEqual(self.rules(f"{i}.sh", before + "\n" + BAD + "\n"), [U])

    def test_review_checks_step(self):
        repo = Path("repo")
        repo.mkdir()
        env = dict(os.environ, HOME=os.getcwd(), TMPDIR=os.getcwd(), PERUN_HEAVY_DIR=os.path.abspath("heavy"), REVIEW_SEMGREP_REGISTRY="0")
        g = lambda *a: subprocess.run(["git", "-c", "user.email=t@example.com", "-c", "user.name=t", *a], cwd=repo, check=True, capture_output=True)  # noqa: E731
        g("init", "-q", ".")
        g("commit", "-q", "--allow-empty", "-m", "base")
        g("branch", "base")
        put(repo, "tools/nightly.sh", NIGHTLY)
        put(repo, ".claude/commands/triage.md", ASK)
        put(repo, "job.service", CASES["job.service"][0])
        put(repo, "job.timer", "[Timer]\nOnCalendar=daily\n")
        put(repo, "other.py", "print(1)\n")
        g("add", ".")
        g("commit", "-q", "-m", "files")
        want = [(".claude/commands/triage.md", N), ("job.service", U), ("tools/nightly.sh", U)]
        for flags in (["--base", "base"], ["--full"]):
            with self.subTest(flags[0]):
                r = subprocess.run(["bash", str(SK / "review_checks.sh"), *flags], cwd=repo, env=env, capture_output=True, text=True)
                rows = [x for x in json.loads(r.stdout) if x["tool"] == "agent-injection"]
                self.assertEqual(sorted((x["file"], x["rule"]) for x in rows), want, r.stderr[-800:])


if __name__ == "__main__":
    unittest.main()
