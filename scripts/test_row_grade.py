#!/usr/bin/env python3
"""row_grade.py and its call in review_checks.sh: CWE-328 for weak hashes, two noisy rules as leads, no row lost. No scanner, no network."""
import json, os, shutil, subprocess, sys, tempfile
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parent.parent
S = ROOT / ".claude/skills/deep-code-review/scripts"
sys.path.insert(0, str(S))
import audit_sweep
from row_grade import grade

FLASK = "python.flask.security.audit.xss.make-response-with-unknown-content.make-response-with-unknown-content"


def row(tool, rule, msg, *also):
    r = {"file": __file__, "line": 1, "tool": tool, "rule": rule, "message": msg, "text": f"{rule}: {msg}"}
    return {**r, "also": [{"tool": t, "rule": x} for t, x in also]} if also else r


def one(r, ran=("semgrep", "bandit", "ruff-security")):
    got = grade([r], ran)
    assert got == [r], got
    assert r["text"] == f"{r['rule']}: {r['message']}", r
    return r["message"]


def twin_strings():
    """The twin collapse writes "also" as strings; grading such a row crashed the whole report."""
    r = {**row("bandit", "B608", "[CWE-89, medium] sql"), "also": ["ruff-security S608: stub"]}
    assert one(r) == "[CWE-89, medium] sql", r


twin_strings()


def tool_grades():
    """The check tool itself grades: one real run over a small repository (needs bandit and ruff)."""
    if not (shutil.which("bandit") and shutil.which("ruff") and shutil.which("git")):
        print("SKIP: no bandit or ruff; the run through review_checks.sh was not tried")
        return
    code = ('import hashlib\n\n\ndef a(x):\n    return hashlib.md5(x).hexdigest()\n\n\n'
            'def b(name):\n    return "INSERT INTO users (name) VALUES(\'" + name + "\')"\n\n\n'
            'def c(name):\n    return f"SELECT name FROM users"\n')
    with tempfile.TemporaryDirectory() as d:
        (Path(d) / "app.py").write_text(code)
        env = dict(os.environ, HOME=d, REVIEW_OFFLINE="1", GIT_CONFIG_NOSYSTEM="1", GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.com",
                   GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.com")
        for a in (["init", "-q"], ["add", "-A"], ["commit", "-qm", "c"]):
            subprocess.run(["git", *a], cwd=d, env=env, check=True, capture_output=True)
        out = subprocess.run(["bash", str(S / "review_checks.sh"), "--full"], cwd=d, env=env, capture_output=True, text=True, timeout=280)
    rows = {r["line"]: r["message"] for r in json.loads(out.stdout) if r["file"].endswith("app.py") and ("CWE-89" in r["message"] or "CWE-32" in r["message"])}
    assert "CWE-328" in rows[5] and "CWE-327" not in rows[5], rows
    assert 9 in rows and not rows[9].startswith("lead:"), rows
    assert rows.get(13, "lead:").startswith("lead:"), rows


def main():
    tool_grades()
    B, S3, S6 = ("bandit", "B324"), ("ruff-security", "S324"), ("ruff-security", "S608")
    assert one(row("bandit", "B324", "weak [CWE-327, high]", S3)) == "weak [CWE-328, high]"
    assert one(row("ruff-security", "S324", "weak")) == "weak [CWE-328]"
    merged = row("semgrep", "x.insecure-hash-algorithm-sha1", "SHA1 [CWE-327, high] [also reported by: bandit B324, ruff-security S324]", B, S3)
    old = merged["text"]
    assert one(merged) == "SHA1 [CWE-328, high] [also reported by: bandit B324, ruff-security S324]"
    assert audit_sweep.norm(merged["text"]) == audit_sweep.norm(old)
    # a row that had no class tag before (ruff alone) keeps its identity, with the old version's text and back
    bare = row("ruff-security", "S324", "weak")
    before = bare["text"]
    one(bare)
    assert audit_sweep.norm(bare["text"]) == before == audit_sweep.norm(before), audit_sweep.norm(bare["text"])
    fp = lambda t: audit_sweep.fingerprint("r", {"tool": "ruff-security", "rule": "S324", "file": "a.py", "text": t})
    assert fp(bare["text"]) == fp(before)
    # a weak cipher keeps 327, alone or with a B324 row merged into it
    assert one(row("bandit", "B304", "cipher [CWE-327, high]")) == "cipher [CWE-327, high]"
    assert one(row("semgrep", "x.insecure-cipher-algorithm-des", "DES [CWE-327, high]", B)) == "DES [CWE-327, high]"

    assert one(row("semgrep", FLASK, "careful [CWE-79, warning]")) == "lead: careful [CWE-79, warning]"
    assert one(row("semgrep", FLASK, "careful [CWE-79, warning]", ("bandit", "B1"))) == "careful [CWE-79, warning]"
    alone = row("bandit", "B608", "sql [CWE-89, medium]")
    old = alone["text"]
    assert one(alone) == "lead: sql [CWE-89, medium]"
    assert audit_sweep.norm(alone["text"]) == audit_sweep.norm(old)
    assert one(row("bandit", "B608", "sql [CWE-89, medium]", S6)) == "sql [CWE-89, medium]"
    assert one(row("bandit", "B608", "sql [CWE-89, medium]"), ran=("bandit",)) == "sql [CWE-89, medium]"  # no ruff, no verdict
    assert one(row("ruff-security", "S608", "sql")) == "sql"
    with tempfile.NamedTemporaryFile("w", suffix=".py") as f:
        f.write('q = "insert into t VALUES ( \'" + x\n')
        f.flush()
        inserted = {**row("bandit", "B608", "sql"), "file": f.name}
        assert one(inserted) == "sql"
        f.seek(0)
        f.write('q = f"""\n  INSERT INTO t (name)\n  VALUES(\'{name}\')\n"""\n')
        f.truncate()
        assert one({**row("bandit", "B608", "sql"), "file": f.name}) == "sql"
    print("test_row_grade: ok")


if __name__ == "__main__":
    main()
