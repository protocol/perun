"""Tests for .claude/skills/deep-code-review/scripts/read_coverage.py (#2534)."""
import json, os, subprocess, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, ".claude/skills/deep-code-review/scripts/read_coverage.py")


def run(*args):
    p = subprocess.run([sys.executable, SCRIPT, *args], capture_output=True, text=True)
    return p.returncode, p.stdout


def line(cwd, *blocks, role="assistant"):
    return json.dumps({"cwd": cwd, "message": {"role": role, "content": list(blocks)}})


def use(i, name, **inp):
    return {"type": "tool_use", "id": i, "name": name, "input": inp}


def res(i, content="ok", err=False):
    return {"type": "tool_result", "tool_use_id": i, "content": content, "is_error": err}


def main():
    with tempfile.TemporaryDirectory() as d:
        d = os.path.realpath(d)
        repo = os.path.join(d, "repo")
        os.mkdir(repo)
        names = [f"f{i}.txt" for i in range(10)]
        for n in names:
            open(os.path.join(repo, n), "w").write("x\n")
        git = ["git", "-C", repo]
        subprocess.run(git + ["init", "-q"], check=True)
        subprocess.run(git + ["add", "."], check=True)

        def tr(name, *lines):
            p = os.path.join(d, name)
            open(p, "w").write("\n".join(lines) + "\n")
            return p

        def a(n):
            return os.path.join(repo, n)

        t = tr("t.jsonl",
               line(repo, use("1", "Read", file_path=a("f0.txt"))), line(repo, res("1"), role="user"),
               line(repo, use("2", "Read", file_path=a("f1.txt"))), line(repo, res("2", [{"type": "text", "text": "x"}]), role="user"),
               line(repo, use("3", "Bash", command="cat f2.txt")), line(repo, res("3"), role="user"),
               line(repo, use("4", "Bash", command="sed -n 1,5p " + a("f3.txt") + " | head -1")), line(repo, res("4"), role="user"),
               line(repo, use("5", "Grep", pattern="x", output_mode="content")),
               line(repo, res("5", f"{a('f4.txt')}:1:x\nf5.txt:2:x"), role="user"),
               line(repo, use("6", "Read", file_path=a("f6.txt"))), line(repo, res("6", "boom", True), role="user"))
        # 10 tracked, f0-f5 opened -> f6 errored in t; f6 is read again in t2
        t2 = tr("t2.jsonl", line(repo, use("7", "Read", file_path=a("f6.txt"))), line(repo, res("7"), role="user"))
        rc, out = run("--repo", repo, "--transcript", t, "--transcript", t2)
        assert rc == 1, out
        assert out.splitlines()[:3] == ["f7.txt", "f8.txt", "f9.txt"], out
        assert out.splitlines()[-1] == "unread 3 of 10 tracked, excluded 0", out

        # errored Read not counted
        rc, out = run("--repo", repo, "--transcript", t)
        assert "f6.txt" in out.splitlines() and "unread 4 of 10" in out, out

        # also-root maps another checkout
        other = os.path.join(d, "other")
        t3 = tr("t3.jsonl", line(other, use("1", "Read", file_path=os.path.join(other, "f9.txt"))), line(other, res("1"), role="user"))
        rc, out = run("--repo", repo, "--transcript", t, "--transcript", t2, "--transcript", t3, "--also-root", other)
        assert out.splitlines()[:2] == ["f7.txt", "f8.txt"], out
        rc, out = run("--repo", repo, "--transcript", t3)
        assert "f9.txt" in out.splitlines(), out

        # exclusions with reasons -> exit 0
        ex = os.path.join(d, "ex.tsv")
        open(ex, "w").write("f7.txt\tgenerated\nf8.txt\tvendored\nf9.txt\tbinary\n")
        rc, out = run("--repo", repo, "--transcript", t, "--transcript", t2, "--exclude", ex)
        assert rc == 0 and out.splitlines()[-1] == "unread 0 of 10 tracked, excluded 3", (rc, out)

        # empty reason -> 2; missing transcript -> 2
        open(ex, "w").write("f7.txt\t\n")
        assert run("--repo", repo, "--transcript", t, "--exclude", ex)[0] == 2
        assert run("--repo", repo, "--transcript", os.path.join(d, "nope.jsonl"))[0] == 2
    print("ok")


def hardening():
    """One case per #2534 review finding (R1-R7, Y1-Y6)."""
    with tempfile.TemporaryDirectory() as d:
        d = os.path.realpath(d)
        repo = os.path.join(d, "repo")
        os.makedirs(os.path.join(repo, "sub"))
        files = ["a.txt", "b.txt", "c.txt", "sub/c.txt", "gone.txt", "5", "n.md", "sub_x.txt", "caf\u00e9.txt", "d.txt", "e.txt"]
        for n in files:
            open(os.path.join(repo, n), "w").write("x\n")
        os.symlink("a.txt", os.path.join(repo, "lnk"))
        git = ["git", "-C", repo]
        subprocess.run(git + ["init", "-q"], check=True)
        subprocess.run(git + ["update-index", "--add", "--cacheinfo", "160000," + "1" * 40 + ",subm"], check=True)
        subprocess.run(git + ["add", "."], check=True)
        os.remove(os.path.join(repo, "gone.txt"))
        every = set(files) | {"lnk"}

        def unread(*pairs, out_all=False):
            """pairs: (tool_use, result) or a bare tool_use (no result)."""
            ls = []
            for i, pr in enumerate(pairs):
                u = pr[0] if isinstance(pr, tuple) else pr
                ls.append(line(repo, u))
                if isinstance(pr, tuple):
                    ls.append(line(repo, pr[1], role="user"))
            t = os.path.join(d, "h.jsonl")
            open(t, "w").write("\n".join(ls) + "\n")
            rc, out = run("--repo", repo, "--transcript", t)
            return set(out.splitlines()[:-1]), rc, out

        def bash(cmd, i="1"):
            return (use(i, "Bash", command=cmd), res(i))

        def credited(*pairs):
            return every - unread(*pairs)[0] - {"subm"}

        assert "subm" not in unread()[0] and "subm" not in every  # Y4 gitlink never listed
        # R1: failed or never-run segments earn nothing
        assert credited(bash("cat a.txt || cat b.txt")) == set()
        assert credited(bash("cat gone.txt; echo done")) == set()
        assert credited(bash("cat a.txt && cat b.txt")) == set()
        assert credited(bash("cat a.txt\ncat b.txt")) == set()
        # R2: heredoc body, redirect target, option value, sed -i earn nothing
        assert credited(bash("cat <<EOF > n.md\ncat sub_x.txt\nEOF")) == set()
        assert credited(bash("cat a.txt > 5")) == set()
        assert credited(bash("head -n 5 b.txt")) == {"b.txt"}
        assert credited(bash("sed -i s/x/y/ c.txt")) == set()
        assert credited(bash("sed -n 1p -e 2p c.txt")) == set()
        assert credited(bash("echo $(cat a.txt)")) == set()
        # R3: cd changes the base, so nothing is credited
        assert credited(bash("cd sub && cat c.txt")) == set()
        # plain pipelines and a sed script argument still work
        assert credited(bash("sed -n 1,2p d.txt | head -1")) == {"d.txt"}
        # R4: non-UTF-8 byte in a transcript does not crash (exit 1 = unread remain, not a traceback)
        t = os.path.join(d, "bin.jsonl")
        open(t, "wb").write(b"\xff\n" + line(repo, use("1", "Read", file_path="a.txt")).encode() + b"\n")
        p = subprocess.run([sys.executable, SCRIPT, "--repo", repo, "--transcript", t], capture_output=True, text=True)
        assert p.returncode == 2 and "Traceback" not in p.stderr, p  # \xff line is bad JSON
        # R5: non-ASCII tracked name is matched
        assert credited((use("1", "Read", file_path=os.path.join(repo, "caf\u00e9.txt")), res("1"))) == {"caf\u00e9.txt"}
        # R6: id-less use and id-less result never pair
        assert credited(({"type": "tool_use", "name": "Read", "input": {"file_path": "a.txt"}}, {"type": "tool_result", "content": "ok"})) == set()
        # R7: non-dict input and null command do not crash
        assert credited((use("1", "Read"), res("1")), ({"type": "tool_use", "id": "2", "name": "Bash", "input": "s"}, res("2")),
                        ({"type": "tool_use", "id": "3", "name": "Bash", "input": {"command": None}}, res("3"))) == set()
        # Y1: tracked symlink is credited as itself, not as its target
        assert credited((use("1", "Read", file_path=os.path.join(repo, "lnk")), res("1"))) == {"lnk"}
        # Y3: matched text and non-file prefixes are not paths; real prefix counts
        g = use("1", "Grep", pattern="x", output_mode="content")
        assert credited((g, res("1", "b.txt: note\nzzz:1:a.txt:2:x\n7:text"))) == set()
        assert credited((g, res("1", "b.txt:3:x"))) == {"b.txt"}
        # tool_use with no tool_result, and errored Bash/Grep
        assert credited(use("1", "Read", file_path="a.txt")) == set()
        assert credited((use("1", "Bash", command="cat a.txt"), res("1", "x", True)), (g, res("2", "b.txt:3:x", True))) == set()
        # Y5: untracked exclude path warns; Y6: empty repo exits 2; bad repo exits 2
        ex = os.path.join(d, "ex.tsv")
        open(ex, "w").write("# c\n\nnope.txt\twhy\n")
        t = os.path.join(d, "h.jsonl")
        p = subprocess.run([sys.executable, SCRIPT, "--repo", repo, "--transcript", t, "--exclude", ex], capture_output=True, text=True)
        assert "not tracked: nope.txt" in p.stderr, p.stderr
        empty = os.path.join(d, "empty")
        os.mkdir(empty)
        subprocess.run(["git", "-C", empty, "init", "-q"], check=True)
        assert run("--repo", empty, "--transcript", t)[0] == 2
        assert run("--repo", d, "--transcript", t)[0] == 2  # not a git repo
        # bad JSON in a transcript exits 2
        open(os.path.join(d, "bad.jsonl"), "w").write("{nope\n")
        assert run("--repo", repo, "--transcript", os.path.join(d, "bad.jsonl"))[0] == 2


if __name__ == "__main__":
    main()
    hardening()
    print("ok hardening")
