"""One checkov call for all files must not lose them all: when it crashes, review_checks.sh asks file by file. Stub checkov, no network."""
import json, os, subprocess, sys, tempfile
from pathlib import Path

RC = Path(os.environ.get("REVIEW_CHECKS") or Path(__file__).resolve().parents[1] / ".claude/skills/deep-code-review/scripts/review_checks.sh")
# as checkov 3.4.17 on a file it may not open: a traceback and exit 2 for the whole call, so no file has a result
STUB = """import json, os, sys
a = sys.argv[1:]; fs = [x for x in a[a.index("-f") + 1:a.index("-o")]]
open(os.environ["LOG"], "a").write("call %d\\n" % len(fs))
if any("boom" in f for f in fs): sys.exit(2)
bad = [{"check_id": "CKV_DOCKER_3", "check_name": "n", "file_abs_path": os.path.abspath(f), "file_line_range": [1, 1]} for f in fs]
print(json.dumps({"check_type": "dockerfile", "results": {"failed_checks": bad, "parsing_errors": []}, "summary": {}}))
"""

with tempfile.TemporaryDirectory(prefix="ckv.") as t:
    t = Path(t).resolve()
    for d in ("bin", "repo", "home"):
        (t / d).mkdir()
    (t / "bin/checkov").write_text(f"#!{sys.executable}\n{STUB}")
    (t / "bin/checkov").chmod(0o755)
    env = dict(os.environ, HOME=str(t / "home"), XDG_CACHE_HOME=str(t / "home"), PATH=f"{t / 'bin'}:{os.environ['PATH']}", LOG=str(t / "log"), REVIEW_OFFLINE="1")
    env.pop("REVIEW_TEST_CMD", None)
    git = lambda *a: subprocess.run(["git", "-C", str(t / "repo"), "-c", "user.name=t", "-c", "user.email=t@example.com", *a], check=True, capture_output=True)
    git("init", "-q")
    git("commit", "-q", "--allow-empty", "-m", "base")
    for n in ("Dockerfile", "Dockerfile.boom"):
        (t / "repo" / n).write_text("FROM alpine\n")
    git("add", "-A")
    git("commit", "-q", "-m", "two")
    r = subprocess.run(["bash", str(RC), "--base", "HEAD~1"], cwd=t / "repo", env=env, capture_output=True, text=True, timeout=110)
    assert (t / "log").exists(), (r.returncode, r.stdout[-1500:], r.stderr[-2500:])
    log = (t / "log").read_text().split("\n")[:-1]
    assert log == ["call 2", "call 1", "call 1"], (log, r.stderr[-2000:])
    rows = [x for x in json.loads(r.stdout[r.stdout.index("["):]) if x.get("tool") == "checkov"]
    assert [x["file"] for x in rows if x["rule"] == "CKV_DOCKER_3"] == ["Dockerfile"], rows
    assert [x for x in rows if x["rule"] == "not-checked"], rows
print("ok: checkov fallback")
