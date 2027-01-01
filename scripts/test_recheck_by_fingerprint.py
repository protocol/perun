#!/usr/bin/env python3
"""Tests: audit_sweep --recheck --fp in made-up repositories with the shipped hub: fixed, unfixed, only moved, deleted, renamed and
tool missing. The checks used are built in (dockerfile-chmod) or hidden from PATH (shellcheck), so nothing has to be installed."""
import json, os, re, subprocess, sys, tempfile
from pathlib import Path

D = Path(__file__).resolve().parent.parent / ".claude/skills/deep-code-review/scripts"
sys.path.insert(0, str(D))
from audit_sweep import fingerprint, tag  # noqa: E402

BAD, GOOD = "FROM ubuntu:24.04\nRUN chmod 777 /app\n", "FROM ubuntu:24.04\n"
OLD = "2020-01-01T00:00:00Z"  # the commit before the report is older than the report


def commit(repo, files, date=None):
    for name, text in files.items():
        f = repo / name
        if text is None:
            f.unlink()
        else:
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(text)
    env = dict(os.environ, **({"GIT_COMMITTER_DATE": date} if date else {}))
    git = ["git", "-C", str(repo), "-c", "user.name=Jane Smith", "-c", "user.email=jane@example.com"]
    for a in (["add", "-A"], ["commit", "-qm", "x"]):
        subprocess.run([*git, *a], check=True, env=env)


def case(t, name, before, after, env):
    """Commits `before`, stores a report of it, commits `after`, then rechecks the first row by its fingerprint."""
    repo = Path(t, name)
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    commit(repo, before, OLD)
    p = subprocess.run(["bash", str(D / "review_checks.sh"), "--repo", str(repo), "--full", "--only", "dockerfile-chmod"],
                       capture_output=True, text=True, env=env, check=True, timeout=300)
    rows = [x for x in json.loads(p.stdout) if x["tool"] == "dockerfile-chmod"]
    assert rows, f"{name}: the made-up fault is not reported: {p.stdout} {p.stderr}"
    report = Path(t, name + ".json")
    report.write_text(json.dumps(rows))
    fp = fingerprint(str(repo.resolve()), tag(json.loads(report.read_text()))[0])
    commit(repo, after)
    return repo, report, fp


def recheck(repo, report, fp, env):
    p = subprocess.run([sys.executable, str(D / "audit_sweep.py"), "--local", str(repo.resolve()), "--recheck", str(report), "--fp", fp],
                       capture_output=True, text=True, env=env, timeout=300)
    return p.returncode, p.stdout + p.stderr


def main():
    with tempfile.TemporaryDirectory() as t:
        tools = Path(t, "bin")  # everything on PATH but shellcheck
        tools.mkdir()
        for folder in os.environ["PATH"].split(os.pathsep):
            for f in Path(folder).iterdir() if os.path.isdir(folder) else ():
                if f.name != "shellcheck" and not (tools / f.name).is_symlink():
                    (tools / f.name).symlink_to(f)
        env = dict(os.environ, PATH=str(tools), HOME=t, REVIEW_OFFLINE="1")
        cases = (("fixed", {"Dockerfile": BAD}, {"Dockerfile": GOOD}, 0, r"0 now: gone"),
                 ("unfixed", {"Dockerfile": BAD}, {"Dockerfile": "# note\n" + BAD}, 1, r"1 now: still there \(line 3\)"),
                 ("moved", {"Dockerfile": BAD}, {"Dockerfile": GOOD, "api/Dockerfile": BAD}, 1, r"moved to api/Dockerfile:2"),
                 ("renamed", {"Dockerfile": BAD}, {"Dockerfile": None, "api/Dockerfile": BAD}, 1, r"moved to api/Dockerfile:2"),
                 ("deleted", {"Dockerfile": BAD, "web/Dockerfile": GOOD}, {"Dockerfile": None}, 0, r"0 now: gone"),
                 ("twin", {"Dockerfile": BAD, "web/Dockerfile": BAD}, {"Dockerfile": GOOD}, 0, r"0 now: gone"))
        for name, before, after, want, said in cases:
            repo, report, fp = case(t, name, before, after, env)
            rc, out = recheck(repo, report, fp, env)
            assert rc == want and re.search(said, out) and fp[:12] in out, f"{name}: exit {rc}: {out}"
        # a list of fingerprints in a file (the sweep's TSV has them in its last column)
        listed = Path(t, "list.tsv")
        listed.write_text(f"repo\tfull\tDockerfile\tr\tdockerfile-chmod\t{fp}\n")
        assert recheck(repo, report, str(listed), env)[0] == 0
        assert recheck(repo, report, "0" * 64, env)[0] == 2, "a fingerprint the report does not hold is not gone"
        # the tool is missing: never "gone", own exit code
        report.write_text(json.dumps([{"file": "Dockerfile", "line": 1, "rule": "SC2086", "text": "SC2086: quote", "tool": "shellcheck"}]))
        commit(repo, {"run.sh": "echo $1\n", "Dockerfile": GOOD + "# x\n"})
        fp = fingerprint(str(repo.resolve()), tag(json.loads(report.read_text()))[0])
        rc, out = recheck(repo, report, fp, env)
        assert rc == 3 and "could not run" in out and "gone" not in out, f"missing tool: exit {rc}: {out}"
    print(f"ok: {len(cases) + 3} checks")


if __name__ == "__main__":
    main()
