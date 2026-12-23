#!/usr/bin/env python3
"""migration_lock_map.py --collapse-old (the hub's --full): leads in migrations unchanged for 90 days become one count row. Fictional SQL, made-up history."""
import datetime, json, os, subprocess, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
S = ROOT / ".claude/skills/deep-code-review/scripts"
sys.dont_write_bytecode = True
sys.path.insert(0, str(S))
from audit_sweep import norm  # noqa: E402

ENV = dict(os.environ, PATH="/usr/bin:/bin:" + os.environ.get("PATH", ""), GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_SYSTEM=os.devnull)
ALTER = "ALTER TABLE orders ADD CONSTRAINT c%d CHECK (id > 0);\n"
M = "migrations/"


def git(d, *a, days=0):
    when = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%S+00:00")
    subprocess.run(["git", "-C", str(d), "-c", "user.name=Acme", "-c", "user.email=a@example.com", *a], check=True, capture_output=True,
                   env=dict(ENV, GIT_AUTHOR_DATE=when, GIT_COMMITTER_DATE=when))


def add(d, name, text, days):
    p = Path(d, M + name)
    p.parent.mkdir(exist_ok=True)
    p.write_text(text)
    git(d, "add", "-A")
    git(d, "commit", "-qm", name, days=days)


def repo(d):
    """base + 5 old leads (400 days), 1 recent lead, 1 lead from a 300-day-old branch merged today."""
    git(d, "init", "-q", "-b", "main")
    add(d, "000_base.sql", "CREATE TABLE orders (id int);\n", 500)
    for i in range(1, 6):
        add(d, f"00{i}_old.sql", ALTER % i, 400)
    git(d, "checkout", "-qb", "side")
    add(d, "007_branch.sql", ALTER % 7, 300)
    git(d, "checkout", "-q", "main")
    add(d, "006_recent.sql", ALTER % 6, 10)
    git(d, "merge", "-q", "--no-ff", "-m", "merge", "side")


def rows(d, *flags, **env):
    r = subprocess.run(["python3", "-I", str(S / "migration_lock_map.py"), *flags, str(d)], capture_output=True, text=True, env=dict(ENV, **env), check=True)
    return [x.split("\t") for x in r.stdout.splitlines()]


class OldMigrations(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.d = Path(self.tmp.name, "r")
        self.d.mkdir()
        repo(self.d)

    def check_collapsed(self, got):
        self.assertEqual(sorted(r[0] for r in got), [".", M + "006_recent.sql", M + "007_branch.sql"])
        row = next(r for r in got if r[0] == ".")
        self.assertEqual(row[2], "sql-old-migration-summary")
        self.assertIn("5 migration-lock hits", row[3])
        self.assertIn("showing 3 of 5; REVIEW_FIXTURE_ROWS=all", row[3])
        self.assertRegex(row[3], r"no commit dated after \d{4}-\d\d-\d\d .*fast-forward of an old branch cannot be seen")
        return row[3]

    def test_old_rows_become_one_count_row(self):
        msg = self.check_collapsed(rows(self.d, "--collapse-old"))
        other = msg.replace("5 migration", "9 migration").replace("of 5;", "of 9;").split("no commit dated")[0] + "no commit dated after 2000-01-01"
        self.assertEqual(norm("migration-lock: " + msg), norm("migration-lock: " + other))

    def test_without_the_flag_and_with_all_rows_every_row_stays(self):
        self.assertEqual(len(rows(self.d)), 7)
        self.assertEqual(len(rows(self.d, "--collapse-old", REVIEW_FIXTURE_ROWS="all")), 7)

    def test_edited_or_untracked_files_keep_their_rows(self):
        Path(self.d, M + "001_old.sql").write_text(ALTER % 11)
        Path(self.d, M + "008_new.sql").write_text(ALTER % 8)
        got = [r[0] for r in rows(self.d, "--collapse-old")]
        self.assertIn(M + "001_old.sql", got)
        self.assertIn(M + "008_new.sql", got)

    def test_shallow_copy_and_no_git_keep_all_rows(self):
        c = Path(self.tmp.name, "shallow")
        git(self.tmp.name, "clone", "-q", "--depth", "1", self.d.as_uri(), str(c))
        self.assertEqual(len(rows(c, "--collapse-old")), 7)
        plain = Path(self.tmp.name, "plain", "migrations")
        plain.mkdir(parents=True)
        for f in Path(self.d, M).glob("*.sql"):
            Path(plain, f.name).write_bytes(f.read_bytes())
        self.assertEqual(len(rows(plain.parent, "--collapse-old", GIT_CEILING_DIRECTORIES=self.tmp.name)), 7)

    def test_hub_full(self):
        r = subprocess.run(["bash", str(S / "review_checks.sh"), "--full", "--repo", str(self.d)], capture_output=True, text=True, env=dict(ENV, PATH="/usr/bin:/bin"))
        got = [[x["file"], str(x["line"]), x["rule"], x["message"]] for x in json.loads(r.stdout) if x["tool"] == "migration-lock"]
        self.check_collapsed(got)


def history(d, ages):
    """A repository under d: a base table, then one commit per age in `ages` (days) adding one lead file."""
    d.mkdir(parents=True, exist_ok=True)
    git(d, "init", "-q", "-b", "main")
    add(d, "000_base.sql", "CREATE TABLE orders (id int);\n", max(ages) + 1)
    for i, age in enumerate(ages, 1):
        add(d, f"{i:03}_m.sql", ALTER % i, age)


class NothingLandedRecentlyIsHidden(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.d = Path(self.tmp.name, "r")

    def files(self, d=None, **env):
        return sorted(r[0].replace(M, "") for r in rows(d or self.d, "--collapse-old", **env))

    def config(self, text):
        p = Path(self.tmp.name, "gitconfig")
        p.write_text(text)
        return str(p)

    def test_old_branch_kept_current_by_a_merge_then_fast_forwarded(self):
        history(self.d, [400] * 4)
        git(self.d, "checkout", "-qb", "feature")
        add(self.d, "010_feature.sql", ALTER % 10, 100)
        git(self.d, "checkout", "-q", "main")
        add(self.d, "011_main.sql", ALTER % 11, 5)
        git(self.d, "checkout", "-q", "feature")
        git(self.d, "merge", "-q", "--no-ff", "-m", "merge main", "main")
        git(self.d, "checkout", "-q", "main")
        git(self.d, "merge", "-q", "--ff-only", "feature")
        self.assertIn("010_feature.sql", self.files())

    def test_user_merge_diff_setting_does_not_hide_merged_files(self):
        self.d.mkdir()
        repo(self.d)
        got = self.files(GIT_CONFIG_GLOBAL=self.config("[log]\n\tdiffMerges = off\n"))
        self.assertIn("007_branch.sql", got)

    def test_user_show_root_setting_does_not_hide_a_first_commit(self):
        self.d.mkdir()
        git(self.d, "init", "-q", "-b", "main")
        Path(self.d, M).mkdir()
        Path(self.d, M + "000_base.sql").write_text("CREATE TABLE orders (id int);\n")
        for i in range(1, 6):
            Path(self.d, M + f"00{i}_m.sql").write_text(ALTER % i)
        git(self.d, "add", "-A")
        git(self.d, "commit", "-qm", "first")
        self.assertEqual(len(self.files(GIT_CONFIG_GLOBAL=self.config("[log]\n\tshowRoot = false\n"))), 5)

    def test_unreadable_commit_date_keeps_all_rows(self):
        history(self.d, [400] * 5)
        out = lambda *a, **k: subprocess.run(["git", "-C", str(self.d), *a], check=True, capture_output=True, text=True, env=ENV, **k).stdout.strip()
        for date in ("", "soon +0000", "0 +0000"):
            body = "tree %s\nparent %s\nauthor A <a@example.com> 1 +0000\ncommitter A <a@example.com> %s\n\nx\n" % (out("rev-parse", "HEAD^{tree}"), out("rev-parse", "main"), date)
            out("update-ref", "HEAD", out("hash-object", "-t", "commit", "-w", "--stdin", "--literally", input=body))
            self.assertEqual(len(self.files()), 5, date)
            out("reset", "-q", "--soft", "HEAD^")

    def test_control_characters_in_a_name_stay_in_one_count_row(self):
        history(self.d, [400] * 3)
        add(self.d, "001\t\t\nodd.sql", ALTER % 9, 400)
        got = rows(self.d, "--collapse-old")
        self.assertEqual([(len(r), r[0]) for r in got], [(4, ".")])
        self.assertIn("4 migration-lock hits", got[0][3])

    def test_three_old_rows_stay_and_four_fold(self):
        history(self.d, [400] * 3)
        self.assertEqual(len(self.files()), 3)
        add(self.d, "004_m.sql", ALTER % 4, 400)
        self.assertEqual(self.files(), ["."])

    def test_old_means_90_days(self):
        history(self.d, [100] * 4 + [80])
        self.assertEqual(self.files(), [".", "005_m.sql"])

    def test_shallow_copy_of_an_old_project_keeps_all_rows(self):
        history(self.d, [400] * 5)
        c = Path(self.tmp.name, "shallow")
        git(self.tmp.name, "clone", "-q", "--depth", "1", self.d.as_uri(), str(c))
        self.assertEqual(len(self.files(c)), 5)

    def test_an_old_clock_on_the_tip_does_not_stop_the_walk(self):
        history(self.d, [400] * 4 + [10])
        Path(self.d, "note.txt").write_text("x")
        git(self.d, "add", "-A")
        git(self.d, "commit", "-qm", "old clock", days=400)
        self.assertEqual(self.files(), [".", "005_m.sql"])

    def test_project_in_a_subfolder(self):
        history(self.d / "app", [400] * 4)
        subprocess.run(["mv", str(self.d / "app" / ".git"), str(self.d / ".git")], check=True)
        git(self.d, "add", "-A")
        git(self.d, "commit", "-qm", "move into app", days=200)
        add(self.d / "app", "005_m.sql", ALTER % 5, 10)
        self.assertEqual(self.files(self.d / "app"), [".", "005_m.sql"])


if __name__ == "__main__":
    unittest.main()
