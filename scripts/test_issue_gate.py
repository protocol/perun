"""issue_gate.py and the finding_guard.py raw-create block: dedupe incl. closed, cap + flock, failed create not counted,
label fallback, shared state dir, area check, corrupt lines, queue titles. Hermetic: stub gh on PATH, temp dirs removed."""
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
GATE = ROOT / ".claude/skills/agentic-delivery/scripts/issue_gate.py"
GUARD = ROOT / ".claude/skills/agentic-delivery/scripts/finding_guard.py"
OPEN = '[{"number":7,"title":"Retry queue stalls after timeout","state":"OPEN","url":"https://example.com/7"}]'
CLOSED = '[{"number":9,"title":"Parser drops quoted fields silently","state":"CLOSED","url":"https://example.com/9"}]'
STUB = r"""#!/bin/sh
d="$STUB_DIR"
if [ "$2" = view ]; then [ "$3" = acme/public ] && { echo PUBLIC; exit 0; }; [ -z "$STUB_VIS" ] && exit 1; echo "$STUB_VIS"; exit 0; fi
if [ "$2" = list ]; then echo "${STUB_LIST:-[]}"; exit 0; fi
p=""; labels=0
for a in "$@"; do [ "$p" = --body-file ] && cat "$a" >> "$d/bodies"; [ "$a" = --label ] && labels=1; p="$a"; done
echo "$PERUN_ISSUE_GATE $*" >> "$d/calls"
[ -n "$STUB_CREATE_FAIL" ] && [ ! -f "$d/failed_once" -o "$STUB_CREATE_FAIL" = always ] && { touch "$d/failed_once"; echo "boom" >&2; exit 1; }
[ -n "$STUB_LABEL_FAIL" ] && [ "$labels" = 1 ] && { echo "could not add label: 'P2' not found" >&2; exit 1; }
echo "https://github.com/${GH_REPO:-acme/widgets}/issues/1"
"""


class T(unittest.TestCase):
    def setUp(self):
        self.d = pathlib.Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.d, True)
        (self.d / "bin").mkdir()
        gh = self.d / "bin/gh"
        gh.write_text(STUB)
        gh.chmod(0o755)
        (self.d / "body.md").write_text("body")
        self.env = {**os.environ, "PATH": f"{self.d}/bin:{os.environ['PATH']}", "PERUN_DIR": str(self.d / "state"), "STUB_DIR": str(self.d)}
        self.env.pop("STUB_LIST", None)
        self.env.pop("GH_REPO", None)

    def run_gate(self, *args, env=None, cwd=None):
        return subprocess.run([sys.executable, str(GATE), *args], capture_output=True, text=True, env=env or self.env, cwd=cwd or self.d)

    def file(self, title, sev="medium", pri="P2", area="ci", env=None, cwd=None):
        return self.run_gate("file", "--title", title, "--body-file", str(self.d / "body.md"), "--priority", pri, "--area", area,
                             "--severity", sev, env=env, cwd=cwd)

    def calls(self):
        p = self.d / "calls"
        return p.read_text().splitlines() if p.exists() else []

    def test_files_with_labels_and_gate_marker(self):
        r = self.file("Cache key ignores locale")
        self.assertEqual((r.returncode, r.stdout.strip()), (0, "https://github.com/acme/widgets/issues/1"))
        self.assertIn("1 issue create", self.calls()[0])
        self.assertIn("--label P2 --label area:ci", self.calls()[0])

    def test_refuses_low_and_nit(self):
        for s in ("low", "nit"):
            r = self.file("Typo in readme", s)
            self.assertEqual(r.returncode, 1)
            self.assertIn("fold into the next PR", r.stderr)
        self.assertEqual(self.calls(), [])

    def test_refuses_open_and_closed_duplicates_via_file_finding(self):
        r = self.file("Retry queue stalls after timeout!", env={**self.env, "STUB_LIST": OPEN})
        self.assertEqual(r.returncode, 1)
        self.assertIn("#7", r.stderr)
        r = self.file("Parser drops quoted fields silently", env={**self.env, "STUB_LIST": CLOSED})
        self.assertEqual(r.returncode, 1)  # regression: a closed issue is still a duplicate
        self.assertIn("#9 [CLOSED]", r.stderr)
        self.assertEqual(self.calls(), [])

    def test_fails_closed_when_search_fails(self):
        (self.d / "bin/gh").write_text("#!/bin/sh\nexit 1\n")
        self.assertEqual(self.file("Anything new here").returncode, 2)

    def test_cap_queues_overflow_exempts_critical_and_lists_titles(self):
        for t in ("Alpha widget leaks handles", "Bravo parser drops quotes", "Charlie cron skips sundays"):
            self.assertEqual(self.file(t).returncode, 0)
        self.assertEqual(self.file("Delta exporter truncates rows").returncode, 3)
        self.assertEqual(self.run_gate("queue").stdout.splitlines(), ["1", "Delta exporter truncates rows"])
        self.assertEqual(self.file("Echo token logged in plain text", "critical", "P0").returncode, 0)
        self.assertEqual(len(self.calls()), 4)

    def test_parallel_filings_never_exceed_the_cap(self):
        ps = [subprocess.Popen([sys.executable, str(GATE), "file", "--title", t, "--body-file", str(self.d / "body.md"), "--priority", "P2",
                                "--area", "ci"], env=self.env, cwd=self.d, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
              for t in ("Aaa one thing", "Bbb two thing", "Ccc three thing", "Ddd four thing", "Eee five thing")]
        self.assertEqual(sorted(p.wait() for p in ps), [0, 0, 0, 3, 3])
        self.assertEqual(len(self.calls()), 3)

    def test_failed_create_is_not_counted_and_exits_2(self):
        env = {**self.env, "STUB_CREATE_FAIL": "always"}
        for i in range(3):
            r = self.file(f"Doomed filing number {i}x", env=env)
            self.assertEqual(r.returncode, 2)
            self.assertIn("boom", r.stderr)
        for t in ("Alpha widget leaks handles", "Bravo parser drops quotes", "Charlie cron skips sundays"):
            self.assertEqual(self.file(t).returncode, 0)  # the three failures did not use the cap

    def test_missing_label_retries_without_labels_and_puts_them_in_body(self):
        r = self.file("Cache key ignores locale", env={**self.env, "STUB_LABEL_FAIL": "1"})
        self.assertEqual(r.returncode, 0)
        last = self.calls()[-1]
        self.assertNotIn("--label", last)
        self.assertIn("Priority: P2\nArea: ci", (self.d / "bodies").read_text())

    def test_area_is_validated(self):
        self.assertEqual(self.file("Cache key ignores locale", area="bad area;rm").returncode, 2)
        self.assertEqual(self.calls(), [])

    def test_default_state_dir_is_the_git_common_dir(self):
        repo = self.d / "repo"
        (repo / "sub").mkdir(parents=True)
        subprocess.run(["git", "init", "-q", str(repo)], check=True)
        env = {k: v for k, v in self.env.items() if k != "PERUN_DIR"}
        self.assertEqual(self.file("Cache key ignores locale", env=env, cwd=repo / "sub").returncode, 0)
        self.assertTrue((repo / ".git/perun-issue-gate/issue-filed.jsonl").exists())
        self.assertFalse((repo / "sub/.perun").exists())

    def test_unwritable_state_dir_exits_2(self):
        (self.d / "blocker").write_text("file, not a dir")
        r = self.file("Cache key ignores locale", env={**self.env, "PERUN_DIR": str(self.d / "blocker/sub")})
        self.assertEqual(r.returncode, 2)
        self.assertEqual(len(r.stderr.strip().splitlines()), 1)

    def test_fallback_regex_allows_flags_between_gh_and_issue_create(self):
        sys.path.insert(0, str(GUARD.parent))
        import finding_guard as fg
        for c in ("gh -R o/r issue create", "FOO=1 gh --repo o/r issue create", "x; gh issue create", "env gh issue create"):
            self.assertTrue(fg.FALLBACK.search(c), c)
        for c in ("echo gh issue create", "gh issue list"):
            self.assertFalse(fg.FALLBACK.search(c), c)

    def test_corrupt_lines_are_skipped(self):
        s = self.d / "state"
        s.mkdir()
        (s / "issue-filed.jsonl").write_text("{not json\n")
        rows = [{"title": "Kept"}, {"title": "No text", "body": None, "priority": "P2", "area": "ci", "severity": "medium", "repo": ""}]
        (s / "issue-queue.jsonl").write_text("garbage\n" + "".join(json.dumps(x) + "\n" for x in rows))
        self.assertEqual(self.file("Cache key ignores locale").returncode, 0)
        self.assertEqual(self.run_gate("queue").stdout.splitlines(), ["2", "Kept", "No text"])

    def banlisted_repo(self):
        repo = self.d / "repo"
        subprocess.run(["git", "init", "-q", str(repo)], check=True)
        (repo / ".banlist.txt").write_text("nightjar-[0-9]\n")
        return repo

    def queued(self):
        return self.run_gate("queue").stdout.splitlines()

    def test_privacy_match_in_title_or_body_is_refused_not_queued(self):
        repo = self.banlisted_repo()
        for title, body, where in (("nightjar-7 stalls", "body", "title"), ("Cache key ignores locale", "ok\nsee nightjar-7", "body line 2")):
            (self.d / "body.md").write_text(body)
            r = self.file(title, cwd=repo)
            self.assertEqual(r.returncode, 1, r.stderr)
            self.assertIn(where, r.stderr)
            self.assertNotIn("nightjar-7", r.stdout + r.stderr)
        (self.d / "body.md").write_text("clean text")
        r = self.file("Cache key ignores locale", area="nightjar-7", cwd=repo)  # sent as a label or, without that label, in the body
        self.assertEqual(r.returncode, 1, r.stderr)
        self.assertNotIn("nightjar-7", r.stdout + r.stderr)
        self.assertEqual((self.calls(), self.queued()), ([], ["0"]))
        self.assertEqual(self.file("Cache key ignores locale", cwd=repo).returncode, 0)

    def test_what_cannot_be_checked_is_refused(self):
        repo = self.banlisted_repo()
        (repo / ".banlist.local.txt").mkdir()  # there, but not readable as a file
        self.assertEqual(self.file("Cache key ignores locale", cwd=repo).returncode, 2)
        (repo / ".banlist.local.txt").rmdir()
        (repo / ".banlist.local.txt").symlink_to(self.d / "gone.txt")  # a link to nothing is not an absent list
        self.assertEqual(self.file("Cache key ignores locale", cwd=repo).returncode, 2)
        (repo / ".banlist.local.txt").unlink()
        (self.d / "body.md").write_bytes(b"caf\xe9")  # not UTF-8
        self.assertEqual(self.file("Cache key ignores locale", cwd=repo).returncode, 2)
        (self.d / "body.md").write_text("clean text")
        git = self.d / "bin/git"
        git.write_text("#!/bin/sh\nexit 1\n")  # no answer inside a repository, so the list is not known
        git.chmod(0o755)
        self.assertEqual(self.file("Cache key ignores locale", cwd=repo).returncode, 2)
        self.assertEqual(self.calls(), [])
        sys.path.insert(0, str(GATE.parent))
        import issue_gate
        self.assertEqual(issue_gate._why(subprocess.TimeoutExpired(["grep", "-e", "nightjar-[0-9]"], 10)), "grep timed out")  # not the list

    def test_a_linked_worktree_reads_the_main_checkouts_list_with_an_old_git_too(self):
        repo, git = self.banlisted_repo(), self.d / "bin/git"
        for args in (["-c", "user.name=Jane Smith", "-c", "user.email=jane@example.com", "commit", "-q", "--allow-empty", "-m", "x"], ["worktree", "add", "-q", str(self.d / "wt")]):
            subprocess.run(["git", "-C", str(repo), *args], check=True)
        (repo / ".banlist.local.txt").write_text("heron-[0-9]\n")
        git.write_text(f'#!/bin/sh\ncase "$*" in *--path-format*) echo "--path-format=absolute"; echo .git; exit 0;; esac\nexec "{shutil.which("git")}" "$@"\n')  # before 2.31: an unknown option is printed
        git.chmod(0o755)
        self.assertEqual(self.file("heron-7 stalls", cwd=self.d / "wt").returncode, 1)
        self.assertEqual(self.calls(), [])

    def test_security_finding_needs_a_repository_known_to_be_private(self):
        for vis in ("", "PUBLIC"):  # unreadable counts as public
            r = self.file("Session token survives logout", "high", "P0", area="security", env={**self.env, "STUB_VIS": vis})
            self.assertEqual(r.returncode, 1)
            self.assertIn("private security advisory", r.stderr)
        self.assertEqual((self.calls(), self.queued()), ([], ["0"]))
        private = {**self.env, "STUB_VIS": "PRIVATE"}
        self.assertEqual(self.file("Session token survives logout", "high", "P0", area="security", env=private).returncode, 0)
        # the issue goes to GH_REPO, so the visibility of that repository counts
        self.assertEqual(self.file("Cookie flag missing on login", "high", "P0", area="security", env={**private, "GH_REPO": "acme/public"}).returncode, 1)
        for area, rc in (("app-security", 1), ("appsec", 1), ("secondary-index", 0)):
            self.assertEqual(self.file(f"Cookie flag missing in {area}", "high", "P0", area=area).returncode, rc, area)

    def queue_rows(self, *titles):
        (self.d / "state").mkdir(exist_ok=True)
        (self.d / "state/issue-queue.jsonl").write_text("".join(
            json.dumps({"title": t, "body": "queued body", "priority": "P2", "area": "ci", "severity": "medium", "repo": ""}) + "\n" for t in titles))

    def test_a_queued_entry_is_filed_only_in_the_repository_it_was_queued_for(self):
        self.queue_rows("Alpha widget leaks handles")
        r = self.file("Cache key ignores locale", env={**self.env, "GH_REPO": "acme/public"})
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.queued(), ["1", "Alpha widget leaks handles"])
        self.assertEqual(self.file("Bravo parser drops quotes").returncode, 0)
        self.assertEqual(self.queued(), ["0"])

    def test_an_entry_queued_by_an_older_version_belongs_to_its_clone(self):
        repo = self.banlisted_repo()
        subprocess.run(["git", "-C", str(repo), "remote", "add", "origin", "git@github.com:Acme/Widgets.git"], check=True)
        queue = repo / ".git/perun-issue-gate/issue-queue.jsonl"
        queue.parent.mkdir()
        old = {"title": "Alpha widget leaks handles", "body": "b", "priority": "P2", "area": "ci", "severity": "medium"}
        queue.write_text(json.dumps(old) + "\n" + json.dumps({**old, "title": "Bravo parser drops quotes", "repo": "acme/widgets"}) + "\n")
        env = {k: v for k, v in self.env.items() if k != "PERUN_DIR"}
        self.file("Typo in readme", "nit", env={**env, "GH_REPO": "acme/public"}, cwd=repo)
        self.assertEqual(len(queue.read_text().splitlines()), 2)
        self.file("Typo in readme", "nit", env={**env, "GH_REPO": "acme/widgets"}, cwd=repo)  # the same repository, named
        self.assertEqual([json.loads(x)["title"] for x in queue.read_text().splitlines()], ["Alpha widget leaks handles"])
        self.file("Typo in readme", "nit", env=env, cwd=repo)
        self.assertEqual(queue.read_text(), "")

    def test_the_next_call_files_the_queue_first_within_the_cap(self):
        self.queue_rows("Alpha widget leaks handles", "Bravo parser drops quotes", "Charlie cron skips sundays")
        r = self.file("Delta exporter truncates rows")
        self.assertEqual(r.returncode, 3, r.stderr)  # the three queued ones took the day's cap
        self.assertEqual([c.split("--title ")[1].split(" --")[0] for c in self.calls()],
                         ["Alpha widget leaks handles", "Bravo parser drops quotes", "Charlie cron skips sundays"])
        self.assertEqual(self.queued(), ["1", "Delta exporter truncates rows"])

    def test_queued_entries_pass_the_same_checks(self):
        repo = self.banlisted_repo()
        self.queue_rows("nightjar-7 stalls", "Retry queue stalls after timeout")
        r = self.file("Cache key ignores locale", cwd=repo, env={**self.env, "STUB_LIST": OPEN})
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn("nightjar-7", r.stderr)
        self.assertEqual(self.queued(), ["1", "nightjar-7 stalls"])  # the match stays, the duplicate moves out and is named
        self.assertIn("issue-dropped.jsonl: Retry queue stalls after timeout", r.stderr)
        self.assertEqual(json.loads((self.d / "state/issue-dropped.jsonl").read_text())["body"], "queued body")
        self.queue_rows("Widget privacy list drops entries")  # those words in a title do not make a duplicate a privacy match
        self.file("Typo in readme", "nit", env={**self.env, "STUB_LIST": OPEN.replace("Retry queue stalls after timeout", "Widget privacy list drops entries")})
        self.assertEqual(self.queued(), ["0"])
        self.assertEqual(len(self.calls()), 1)

    def test_an_issue_the_search_does_not_list_yet_is_not_filed_twice(self):
        title = "Alpha widget leaks handles"
        self.queue_rows(title, title)
        r = self.file(title)  # the stub's search never lists what was just created
        self.assertEqual((r.returncode, len(self.calls()), self.queued()), (1, 1, ["0"]), r.stderr)
        self.assertIn(f"{title} https://github.com/acme/widgets/issues/1", r.stderr)
        self.assertEqual(self.file(title, env={**self.env, "GH_REPO": "acme/public"}).returncode, 0)  # not filed in that repository
        filed = self.d / "state/issue-filed.jsonl"
        filed.write_text("".join(json.dumps({**x, "id": x["id"] - 2 * 3600 * 10**9}) + "\n" for x in map(json.loads, filed.read_text().splitlines())))
        self.assertEqual(self.file(title).returncode, 0)  # after an hour the search alone decides
        filed.write_text("")
        self.queue_rows("Кеш теряет ключ")  # letters of every alphabet count
        self.assertEqual((self.file("Кеш теряет ключ").returncode, len(self.calls()), self.queued()), (1, 4, ["0"]))
        self.assertEqual([self.file(t).returncode for t in ("Кеш API", "Сбой API")], [0, 0])  # two issues

    def test_a_failed_search_or_create_keeps_the_queue(self):
        self.queue_rows("Alpha widget leaks handles")
        self.file("Cache key ignores locale", env={**self.env, "STUB_CREATE_FAIL": "always"})
        self.assertEqual(self.queued(), ["1", "Alpha widget leaks handles"])
        (self.d / "bin/gh").write_text("#!/bin/sh\nexit 1\n")
        self.assertEqual(self.file("Bravo parser drops quotes").returncode, 2)
        self.assertEqual(self.queued(), ["1", "Alpha widget leaks handles"])

    def hook(self, cmd, gate_env=False):
        env = {k: v for k, v in self.env.items() if k != "PERUN_ISSUE_GATE"}
        if gate_env:
            env["PERUN_ISSUE_GATE"] = "1"
        return subprocess.run([sys.executable, str(GUARD)], input=json.dumps({"tool_name": "Bash", "tool_input": {"command": cmd}}),
                              capture_output=True, text=True, env=env).returncode

    def test_hook_blocks_every_raw_create_form(self):
        for c in ('gh issue create --title "Fresh" --body x', "PERUN_ISSUE_GATE=1 gh issue create --title Fresh",
                  "gh -R o/r issue create --title Fresh", "gh --repo=o/r issue create --title Fresh",
                  "cd x && gh issue create -t Fresh", "gh api repos/o/r/issues -f title=x", "gh api -X POST repos/o/r/issues",
                  "gh api repos/o/r/issues --input body.json", "gh api --method POST /repos/o/r/issues",
                  "true a#b; gh issue create --title t", "FOO=1 gh -R o/r issue create --title t", "env FOO=1 gh issue create -t x",
                  "sudo gh issue create -t x", "true\ngh issue create -t x", "(gh issue create -t x)", "x | gh issue create -t x"):
            self.assertEqual(self.hook(c), 2, c)
        self.assertEqual(self.hook('gh issue create --title "Fresh thing"', gate_env=True), 0)

    def test_hook_allows_mentions_and_reads(self):
        for c in ('git commit -m "docs: gh issue create is gated"', 'echo "gh issue create"', "gh issue list", "gh api repos/o/r/issues",
                  "gh api -X GET repos/o/r/issues", "gh pr create --title x",
                  "echo gh issue create", "cat <<EOF\nnote: gh issue create is gated\nEOF", "git commit -m x # gh issue create"):
            self.assertEqual(self.hook(c), 0, c)


if __name__ == "__main__":
    unittest.main()
