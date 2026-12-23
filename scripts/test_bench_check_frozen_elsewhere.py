#!/usr/bin/env python3
"""Offline tests for bench_check --changed: a frozen list in any folder guards the files it names.

Three tests drive main() on a throwaway git repository. The fourth replays this repository's own history,
where a cleanup and its repair landed as one commit that the gate must pass; it says "did not run", and is
not counted, when those commits are not in the clone (a shallow clone or an unpacked archive).
"""
import contextlib, io, shutil, subprocess, sys, tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import bench_check as bc

BASE, LANDED = "9d8c56992bd85075846b59a6164a7d1a09487e66", "f2eb3d43740d65393f7ccc562ab73cf33839712b"
H = "0" * 64  # the name check reads paths only; rule e checks hashes


def git(repo, *a):
    return subprocess.run(["git", "-c", "gc.auto=0", "-c", "maintenance.auto=false", "-c", "user.name=t",
                           "-c", "user.email=t@example.com", "-C", str(repo), *a], check=True, capture_output=True).stdout.decode()


def put(repo, path, text):
    f = repo / path
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(text)


def fixture(tmp):
    """main: bench b freezes files of bench a and a shared script; its addendum list freezes one more."""
    git(tmp, "init", "-q", "-b", "main")
    for p in ("docs/bench/a/results/v.json", "docs/bench/a/results/w.json", "docs/bench/a/notes.md",
              "docs/bench/b/own.txt", "scripts/tool.py", "README.md", "docs/bench/b/README.md"):
        put(tmp, p, p + "\n")
    put(tmp, "docs/bench/b/SHA256-frozen.txt",
        "".join(f"{H}  {p}\n" for p in ("docs/bench/a/results/v.json", "scripts/tool.py", "README.md", "../a/gone.json")))
    put(tmp, "docs/bench/b/runs/SHA256-frozen-addendum-1.txt", f"{H}  docs/bench/a/results/w.json\n")
    git(tmp, "add", "-A")
    git(tmp, "commit", "-qm", "base")


def changed(tmp, edit):
    """Exit code and output of --changed main after edit(repo) is committed on a fresh branch."""
    git(tmp, "checkout", "-q", "-B", "work", "main")
    edit(tmp)
    git(tmp, "add", "-A")
    git(tmp, "commit", "-qm", "work")
    out, old = io.StringIO(), bc.REPO
    bc.REPO = tmp
    try:
        with contextlib.redirect_stdout(out):
            code = bc.main(["--changed", "main"])
    finally:
        bc.REPO = old
    return code, out.getvalue()


def test_files_named_by_another_list_are_guarded(tmp):
    fixture(tmp)
    for edit, name in ((lambda r: (r / "docs/bench/a/results/v.json").unlink(), "docs/bench/a/results/v.json"),
                       (lambda r: put(r, "docs/bench/a/results/v.json", "edited\n"), "docs/bench/a/results/v.json"),
                       (lambda r: git(r, "mv", "docs/bench/a/results", "docs/bench/a/old"), "docs/bench/a/results/w.json"),
                       (lambda r: (r / "scripts/tool.py").unlink(), "scripts/tool.py"),
                       (lambda r: put(r, "docs/bench/a/results/w.json", "edited\n"), "docs/bench/a/results/w.json")):
        code, out = changed(tmp, edit)
        assert code == 1 and f"{name} changed or deleted after this list froze it" in out, (name, out)


def test_a_list_cannot_be_dropped_or_edited(tmp):
    fixture(tmp)
    name = "docs/bench/b/runs/SHA256-frozen-addendum-1.txt"  # not a bench's own list
    for edit in (lambda r: (r / name).unlink(),
                 lambda r: put(r, name, f"{H}  docs/bench/a/notes.md\n"),
                 lambda r: git(r, "mv", name, name + ".bak")):
        code, out = changed(tmp, edit)
        assert code == 1 and f"{name}: frozen list touched" in out, out


def test_allowed_changes_pass(tmp):
    fixture(tmp)
    for edit in (lambda r: put(r, "scripts/tool.py", "evolved\n"),  # shared tools outside docs/bench evolve
                 lambda r: put(r, "README.md", "evolved\n"),
                 lambda r: (r / "README.md").unlink(),  # the list's bare "README.md" is the one in its own dir
                 lambda r: put(r, "docs/bench/a/notes.md", "more\n"),  # no list names it
                 lambda r: put(r, "docs/bench/a/gone.json", "{}\n")):  # restores a file that was already missing
        code, out = changed(tmp, edit)
        assert code == 0 and "clean" in out, out


def test_real_repaired_cleanup_passes(tmp):
    if any(subprocess.run(["git", "-C", str(bc.REPO), "cat-file", "-e", c + "^{commit}"], capture_output=True).returncode
           for c in (BASE, LANDED)):
        print("test_bench_check_frozen_elsewhere: history replay did not run (commits not in this clone)")
        return False
    f = git(bc.REPO, "diff", "--name-status", "--no-renames", "-z", BASE, LANDED).split("\0")[:-1]
    errs = bc.frozen_touched(BASE, dict(zip(f[1::2], f[::2])))
    assert errs == [], errs


TESTS = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
ran = 0
for test in TESTS:
    tmp = Path(tempfile.mkdtemp()).resolve()
    try:
        ran += test(tmp) is not False
    finally:
        shutil.rmtree(tmp)
print(f"test_bench_check_frozen_elsewhere: Tests: {ran}/{ran} ok")
