#!/usr/bin/env python3
"""Tests for perun_doctor.py leftover_branches: a local bare repository as the remote and a stand-in for gh."""
import contextlib, io, json, os, re, subprocess, sys, tempfile, unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import perun_doctor  # noqa: E402

GH = """#!{py}
import json, os, sys
if sys.argv[1:3] == ["repo", "view"]:
    sys.exit(print(json.dumps({{"isFork": "STUB_FORK" in os.environ}})))
prs = json.load(open(os.environ["STUB_PRS"]))
state = sys.argv[sys.argv.index("--state") + 1] if "--state" in sys.argv else "open"
print(json.dumps([p for p in prs if state in ("all", p["state"])]))
"""


def pr(head, state="open", base="main", fork=False):
    return {"headRefName": head, "baseRefName": base, "isCrossRepository": fork, "state": state}


class LeftoverBranches(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.tmp = Path(d.name)
        self.repo, origin, gh = self.tmp / "r", self.tmp / "o.git", self.tmp / "gh"
        gh.write_text(GH.format(py=sys.executable))
        gh.chmod(0o755)
        env = mock.patch.dict(os.environ, {"GH": str(gh), "STUB_PRS": str(self.tmp / "prs.json"),
                                           "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"})
        env.start()
        self.addCleanup(env.stop)
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(origin)], check=True)
        subprocess.run(["git", "init", "-q", "-b", "main", str(self.repo)], check=True)
        self.git("remote", "add", "origin", str(origin))
        self.commit("main", "2020-01-01T00:00:00Z")
        for name, date in (("has-open-pr", "2021-01-01"), ("had-closed-pr", "2022-01-01"), ("never-had-pr", "2023-01-01")):
            self.commit(name, date + "T00:00:00Z")
        self.prs(pr("has-open-pr"), pr("had-closed-pr", "closed"))

    def git(self, *args, date=None):
        env = {**os.environ, "GIT_AUTHOR_NAME": "T", "GIT_AUTHOR_EMAIL": "t@example.com",
               "GIT_COMMITTER_NAME": "T", "GIT_COMMITTER_EMAIL": "t@example.com"}
        if date:
            env["GIT_AUTHOR_DATE"] = env["GIT_COMMITTER_DATE"] = date
        return subprocess.run(["git", "-C", str(self.repo), *args], env=env, check=True, capture_output=True, text=True).stdout

    def commit(self, branch, date):
        self.git("commit", "-q", "--allow-empty", "-m", branch, date=date)
        self.git("push", "-q", "origin", f"HEAD:refs/heads/{branch}")

    def prs(self, *prs):
        (self.tmp / "prs.json").write_text(json.dumps(prs))

    def listed(self, detail):
        return re.findall(r"(?m)^      .*?  (\S+)  ->", detail)

    def test_lists_closed_and_never_opened_oldest_first(self):
        before = self.git("ls-remote", "origin")
        status, detail = perun_doctor.leftover_branches(self.repo)
        self.assertEqual(status, "INFO")
        self.assertTrue(detail.startswith("2 branch(es) on origin without an open pull request"), detail)
        self.assertEqual(self.listed(detail), ["had-closed-pr", "never-had-pr"])
        self.assertRegex(detail, r"\d{3,} days  had-closed-pr  ->  git push origin --delete refs/heads/had-closed-pr\n")
        self.assertEqual(self.git("ls-remote", "origin"), before, "read-only")

    def test_printed_command_deletes_only_the_branch(self):
        self.git("tag", "never-had-pr")
        self.git("push", "-q", "origin", "refs/tags/never-had-pr")
        cmd = re.search(r"git push origin --delete \S*never-had-pr", perun_doctor.leftover_branches(self.repo)[1])[0]
        self.git(*cmd.split()[1:])
        left = self.git("ls-remote", "origin")
        self.assertIn("refs/tags/never-had-pr", left)
        self.assertNotIn("refs/heads/never-had-pr", left)

    def test_base_of_an_open_pr_is_used_and_a_fork_head_is_not(self):
        self.prs(pr("has-open-pr", base="had-closed-pr"), pr("never-had-pr", fork=True))
        self.assertEqual(self.listed(perun_doctor.leftover_branches(self.repo)[1]), ["never-had-pr"])

    def test_only_main_left_is_ok(self):
        self.prs(pr("has-open-pr"), pr("had-closed-pr"), pr("never-had-pr"))
        self.assertEqual(perun_doctor.leftover_branches(self.repo)[0], "OK")

    def test_twenty_oldest_and_a_commit_this_clone_does_not_have(self):
        for i in range(22):
            self.git("push", "-q", "origin", f"HEAD:refs/heads/extra-{i:02}")
        other = self.tmp / "other"
        subprocess.run(["git", "clone", "-q", str(self.tmp / "o.git"), str(other)], check=True)
        self.repo, mine = other, self.repo
        self.commit("elsewhere", "2019-01-01T00:00:00Z")
        self.repo = mine
        detail = perun_doctor.leftover_branches(self.repo)[1]
        self.assertTrue(detail.startswith("25 branch(es)"), detail)
        self.assertEqual(len(self.listed(detail)), 20)
        self.assertNotIn("elsewhere", self.listed(detail), "unknown age sorts last")

    def test_no_age_known_claims_no_oldest(self):
        shallow = self.tmp / "shallow"
        subprocess.run(["git", "clone", "-q", "--single-branch", (self.tmp / "o.git").as_uri(), str(shallow)], check=True)
        self.repo, mine = shallow, self.repo
        self.git("fetch", "-q", "--depth=1", "origin", "main")
        detail = perun_doctor.leftover_branches(shallow)[1]
        self.repo = mine
        self.assertNotIn("Oldest", detail)
        self.assertIn("ages are unknown", detail)
        self.assertEqual(self.listed(detail), ["had-closed-pr", "never-had-pr"])

    def test_partial_clone_fetches_nothing(self):
        origin, part = self.tmp / "o.git", self.tmp / "part"
        subprocess.run(["git", "-C", str(origin), "config", "uploadpack.allowFilter", "true"], check=True)
        subprocess.run(["git", "clone", "-q", "--filter=blob:none", "--single-branch", origin.as_uri(), str(part)], check=True)
        self.commit("later", "2024-01-01T00:00:00Z")  # a commit the partial clone does not have
        self.repo = part
        before = self.git("count-objects", "-v")
        self.assertIn("age unknown  later", perun_doctor.leftover_branches(part)[1])
        self.assertEqual(self.git("count-objects", "-v"), before)

    def test_branch_name_is_quoted_in_the_command(self):
        self.git("push", "-q", "origin", "HEAD:refs/heads/a;$b")
        self.assertIn("--delete 'refs/heads/a;$b'", perun_doctor.leftover_branches(self.repo)[1])

    def test_doctor_table_has_the_row(self):
        with mock.patch.dict(os.environ, {"DCR_NO_PROBE": "1"}):
            rows = perun_doctor.check(self.repo, self.tmp)
        self.assertIn("leftover branches", [r[1] for r in rows])

    def test_warning_and_list_command_use_the_given_remote(self):
        up = self.tmp / "up.git"
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(up)], check=True)
        self.git("remote", "add", "upstream", str(up))
        self.git("push", "-q", "upstream", "HEAD:refs/heads/main", "HEAD:refs/heads/only-upstream")
        out = self.cli("--branches-warning", "--remote", "upstream")
        self.assertEqual(len(out), 1, out)
        self.assertIn("1 branch(es) on upstream", out[0])
        cmd = out[0].split("list them: ")[1].split()
        self.assertEqual(cmd[:2], ["python3", "scripts/perun_doctor.py"])
        self.assertEqual(self.listed("\n".join(self.cli(*cmd[2:]))), ["only-upstream"])

    def assert_not_checked(self, why):
        status, detail = perun_doctor.leftover_branches(self.repo)
        self.assertEqual(status, "INFO")
        self.assertTrue(detail.startswith("NOT CHECKED (") and why in detail, detail)

    def test_without_gh(self):
        with mock.patch.dict(os.environ, {"GH": str(self.tmp / "no-gh")}):
            self.assert_not_checked("gh program was not found")

    def test_fork(self):
        with mock.patch.dict(os.environ, {"STUB_FORK": "1"}):
            self.assert_not_checked("is a fork")

    def test_main_is_never_listed(self):
        self.prs()
        self.assertEqual(self.listed(perun_doctor.leftover_branches(self.repo)[1]), ["has-open-pr", "had-closed-pr", "never-had-pr"])

    def test_gh_fails(self):
        with mock.patch.dict(os.environ, {"GH": "false"}):
            self.assert_not_checked("false repo failed")

    def test_gh_answer_unreadable(self):
        (self.tmp / "gh").write_text("#!/bin/sh\necho not-json\n")
        self.assert_not_checked("unreadable")

    def test_too_many_pull_requests(self):
        self.prs(*[pr(f"p{i}") for i in range(1000)])
        self.assert_not_checked("or more open pull requests")

    def test_remote_unreachable(self):
        self.git("remote", "set-url", "origin", str(self.tmp / "gone.git"))
        self.assert_not_checked("git ls-remote failed")

    def cli(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(perun_doctor.main([str(self.repo), *args]), 0)
        return out.getvalue().splitlines()

    def test_warning_is_one_line_with_the_count(self):
        out = self.cli("--branches-warning")
        self.assertEqual(out, ["warning: 2 branch(es) on origin without an open pull request; list them: "
                               "python3 scripts/perun_doctor.py --branches"])
        with mock.patch.dict(os.environ, {"GH": "false"}):
            out = self.cli("--branches-warning")
            self.assertEqual(len(out), 1)
            self.assertIn("NOT CHECKED", out[0])
        self.assertIn("never-had-pr", "\n".join(self.cli("--branches")))


def starts_on_a_prereg_tag(workflow):
    """True when pushing a `prereg/<name>` tag may start the workflow: `create`, `push` without a `tags` or `branches`
    filter, or a `tags` pattern that does not begin with "v"."""
    on = re.search(r"(?ms)^on:(.*?)(?=^\S|\Z)", workflow)[1]
    inline = on.split("\n")[0].split("#")[0]
    if re.search(r"\b(push|create)\b", inline) or re.search(r"(?m)^  (create:|- *(push|create)\b)", on):
        return True
    push = re.search(r"(?ms)^  push:(.*?)(?=^  \S|\Z)", on)
    if not push:
        return False
    tags = re.search(r"(?m)^    tags:(.*\n(?:      .*\n)*)", push[1])
    if not tags:
        return not re.search(r"(?m)^    branches:", push[1])
    first, *items = tags[1].split("\n")
    patterns = first.strip(" []").split(",") if first.strip() else [i.strip()[1:] for i in items if i.strip()]
    return not all(p.strip(" \"'").startswith("v") for p in patterns)


class PlanTag(unittest.TestCase):
    def test_no_workflow_starts_on_a_prereg_tag(self):
        for wf in sorted((ROOT / ".github/workflows").glob("*.y*ml")):
            self.assertFalse(starts_on_a_prereg_tag(wf.read_text()), wf.name)

    def test_the_check_sees_every_spelling(self):
        for on in (" push\n", " [push, create]\n", "\n  - push\n", "\n  create:\n", "\n  push:\n",
                   '\n  push:\n    tags: ["**"]\n', '\n  push:\n    tags:\n      - "prereg/**"\n',
                   "\n  push:\n    tags:\n      - 'v*'\n      - '**'\n"):
            self.assertTrue(starts_on_a_prereg_tag(f"on:{on}jobs:\n"), on)
        for on in (" pull_request\n", "\n  push:\n    branches: [main]\n", '\n  push:\n    tags:\n      - "v*"\n'):
            self.assertFalse(starts_on_a_prereg_tag(f"on:{on}jobs:\n"), on)


if __name__ == "__main__":
    unittest.main()
