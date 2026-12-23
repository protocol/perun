#!/usr/bin/env python3
# semgrep-live-test
"""Tests for real_misses.py and proof of the rows in docs/real-misses.tsv.

Always: made-up cases, the column rules, and that `found_by` and `test` exist. With REQUIRE_SEMGREP=1 or
LAST_RELEASE=<tag>, each row the last release does not have (every row if it has no table) must pass on the current
files and fail at `old_output` on the files of the last release. Without LAST_RELEASE the last release is the
newest commit on origin/main that changed the VERSION file.
"""
import contextlib
import io
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import real_misses  # noqa: E402
from lesson_replay import EXC_RE  # noqa: E402

VERSION_FILE = ".claude/skills/deep-code-review/VERSION"


def problems(text, root):
    """Column rules and missing files as a list of messages; raises ValueError where `rows` does."""
    bad = []
    for issue, (what, found_by, needs, test, _) in real_misses.rows(text).items():
        rules = {"issue is not a number": issue.isdigit(), "what is over 160 characters": len(what) <= 160,
                 "what has a link": not re.search(r"://|\]\(", what), "needs is over 60 characters": len(needs) <= 60,
                 "found_by is missing": (Path(root) / found_by).is_file(),
                 "test is not scripts/test_*.py or test-*.sh": re.fullmatch(r"scripts/(test_[\w.-]+\.py|test-[\w.-]+\.sh)", test),
                 "test is missing": (Path(root) / test).is_file()}
        bad += [f"{issue}: {name}" for name, good in rules.items() if not good]
    return bad


def judge(old_output, had_found_by, code, output):
    """"" when the run on the last release proves a miss, else why not. `had_found_by`: that release has the tool."""
    if code == 0:
        return "the last release passes or skips the test"
    hits = [line for line in output.splitlines() if old_output in line]
    if not hits:
        return "the test fails on the last release without old_output"
    errors = [EXC_RE.match(line) for line in hits]
    crash = all(e and not e[1].endswith("AssertionError") for e in errors) or "\nFAILED (errors=" in output
    if had_found_by and crash:  # unittest ends with "FAILED (errors=1)" when nothing but errors stopped it
        return "the test crashes on the last release"
    return ""


def run_test(root, test):
    """(exit code, stdout and stderr) of one row's test, run from the files under `root`."""
    cmd = ["bash" if test.endswith(".sh") else sys.executable, str(Path(root) / test)]
    r = subprocess.run(cmd, cwd=root, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace",
                       timeout=600)
    return r.returncode, r.stdout


def prove(repo, commit, fields):
    """"" when the row's test passes on the files in `repo` and shows the miss on the files of `commit`.
    Unpacks `commit` without docs/bench into a temporary folder, removed afterwards."""
    _, found_by, _, test, old_output = fields
    if run_test(repo, test)[0]:
        return "the test fails on the current files"
    tar = subprocess.run(["git", "-C", str(repo), "archive", commit, "--", ".", ":!docs/bench"], capture_output=True,
                         check=True, timeout=120).stdout
    with tempfile.TemporaryDirectory() as d:
        with tarfile.open(fileobj=io.BytesIO(tar)) as t:
            t.extractall(d, filter="data")
        had = (Path(d) / found_by).is_file()
        (Path(d) / test).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(Path(repo) / test, Path(d) / test)
        return judge(old_output, had, *run_test(d, test))


def check_rows(repo, last_release=""):
    """One message per row that is not proven or is gone. Raises when there is no last release."""
    commit = last_release or real_misses.git(repo, "log", "-1", "--format=%H", "origin/main", "--", VERSION_FILE).strip()
    if not commit:
        raise ValueError("no release commit on origin/main")
    now = real_misses.rows((Path(repo) / real_misses.TABLE).read_text(encoding="utf-8"))
    text = real_misses.table_at(repo, commit)
    old = real_misses.rows(text or "")
    bad = [f"{i}: the row of the last release is gone" for i in old if i not in now]
    for i, fields in now.items():
        if (last_release or text is not None) and i not in old:
            why = prove(repo, commit, fields)
            print(f"row {i} against {commit}: {why or 'proven'}")
            bad += [f"{i}: {why}"] if why else []
    return bad


def made_up_cases():
    """The proof, the row selection and the release text on a throwaway repository."""
    line = "miss: x"
    for had, code, out, accepted in [
            (True, 1, line, True), (True, 1, "AssertionError: " + line, True), (True, 1, "another", False),
            (True, 0, line, False), (True, 0, "SKIP: no scanner", False),
            (True, 1, "KeyError: " + line, False), (True, 1, line + "\nFAILED (errors=1)", False),
            (False, 1, "ModuleNotFoundError: " + line, True)]:
        assert (judge(line, had, code, out) == "") is accepted, (had, code, out)

    def row(n, what="It is fixed.", old="miss: x"):
        return "\t".join([n, what, "tool.py", "nothing", "scripts/test_tool.py", old]) + "\n"

    with tempfile.TemporaryDirectory() as t:
        repo = Path(t) / "repo"

        def put(rel, text):
            (repo / rel).parent.mkdir(parents=True, exist_ok=True)
            (repo / rel).write_text(text, encoding="utf-8")

        def commit():
            for args in (["add", "-A"], ["-c", "user.name=T", "-c", "user.email=t@example.com", "-c",
                                         "commit.gpgsign=false", "commit", "-qm", "x", "--allow-empty"]):
                real_misses.git(repo, *args)
            return real_misses.git(repo, "rev-parse", "HEAD").strip()

        repo.mkdir()
        real_misses.git(repo, "init", "-q")
        put(VERSION_FILE, "1.0.0\n")
        put(".claude-plugin/plugin.json", '{"repository": "https://example.com/r"}')
        put("tool.py", "FOUND = False\n")
        no_table = commit()
        put(real_misses.TABLE, "# c\n" + row("1"))
        with_one = commit()
        put("tool.py", "FOUND = True\n")
        put("scripts/test_tool.py", "import sys\nfrom pathlib import Path\n"
            "sys.path.insert(0, str(Path(__file__).resolve().parent.parent))\nimport tool\n"
            "sys.exit(None if tool.FOUND else 'miss: x')\n")
        put("docs/bench/big", "x")
        fields = real_misses.rows(row("1"))["1"]
        assert prove(repo, no_table, fields) == ""
        fixed = commit()
        assert "passes or skips" in prove(repo, fixed, fields)
        put("tool.py", "FOUND = False\n")
        assert "current files" in prove(repo, no_table, fields)
        put("tool.py", "FOUND = True\n")

        assert problems(row("1"), repo) == []
        # a comment has no tab; a row that starts with "#" has tabs and is checked like any row
        assert problems("# a comment\n" + row("#2802"), repo) == ["#2802: issue is not a number"]
        assert real_misses.block(repo, "1.1.0", with_one) == ""  # no new row
        assert real_misses.block(repo, "1.1.0", no_table) == ""  # no table at the last release
        put(real_misses.TABLE, row("1") + row("2"))
        one = real_misses.block(repo, "1.1.0", with_one)
        assert one == ("**Real misses fixed: 1** (each has a test that fails on v1.0.0 and passes on this version)\n\n"
                       "- It is fixed. Found by `tool.py`, needs nothing. ([report](https://example.com/r/issues/2), "
                       "[test](https://example.com/r/blob/v1.1.0/scripts/test_tool.py))\n\n"), one
        put(real_misses.TABLE, row("1") + row("2") + row("3"))
        assert real_misses.block(repo, "1.1.0", with_one).startswith("**Real misses fixed: 2**")
        # rows chosen against origin/main: the newest commit there that changed VERSION
        real_misses.git(repo, "update-ref", "refs/remotes/origin/main", with_one)
        assert check_rows(repo) == []  # the newest VERSION commit there has no table: nothing to prove
        put(real_misses.TABLE, row("1"))
        assert check_rows(repo, fixed) == []  # LAST_RELEASE has the row already
        put(VERSION_FILE, "1.0.1\n")
        put("tool.py", "FOUND = False\n")
        put(real_misses.TABLE, row("1"))
        real_misses.git(repo, "update-ref", "refs/remotes/origin/main", commit())
        put("tool.py", "FOUND = True\n")
        put(real_misses.TABLE, row("1") + row("2"))
        assert check_rows(repo) == []
        put(real_misses.TABLE, row("1") + row("2", old="miss: other"))
        assert check_rows(repo) == ["2: the test fails on the last release without old_output"]
        put(real_misses.TABLE, row("2"))
        assert "1: the row of the last release is gone" in check_rows(repo)

        for bad in ("1\ta\tb\tc\td\n", row("1") + row("1"), row("1", what=" ")):
            put(real_misses.TABLE, bad)
            try:
                real_misses.block(repo, "1.1.0", with_one)
            except ValueError:
                continue
            raise AssertionError(f"accepted: {bad!r}")
        assert problems(row("1", what="See https://example.com"), repo) == ["1: what has a link"]
        assert problems(row("1").replace("tool.py\tnothing", "gone.py\tnothing"), repo) == ["1: found_by is missing"]

        shallow = Path(t) / "shallow"
        real_misses.git(t, "clone", "-q", "--depth", "1", repo.as_uri(), str(shallow))
        try:
            real_misses.block(shallow, "1.1.0", "HEAD")
        except ValueError as e:
            assert "shallow" in str(e)
        else:
            raise AssertionError("shallow clone accepted")


if __name__ == "__main__":
    required = os.environ.get("REQUIRE_SEMGREP") == "1"
    if required and not shutil.which("semgrep"):
        sys.exit("REQUIRE_SEMGREP=1 and no semgrep on PATH")
    with contextlib.redirect_stdout(io.StringIO()):  # its made-up row results would read as real ones
        made_up_cases()
    bad = problems((ROOT / real_misses.TABLE).read_text(encoding="utf-8"), ROOT)
    last = os.environ.get("LAST_RELEASE", "")
    if required or last:
        bad += check_rows(ROOT, last)
    else:
        print("SKIP: rows not run on the last release (set LAST_RELEASE=<tag> or REQUIRE_SEMGREP=1)")
    if bad:
        sys.exit("\n".join(bad))
    print("test_real_misses: OK")
