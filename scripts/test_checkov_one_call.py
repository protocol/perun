"""One checkov call for all files shows what one call per file shows: no file hides the findings of another, and no variable's default hides a resource. Stub checkov, no network."""
import json, os, subprocess, sys, tempfile
from pathlib import Path

RC = Path(os.environ.get("REVIEW_CHECKS") or Path(__file__).resolve().parents[1] / ".claude/skills/deep-code-review/scripts/review_checks.sh")
# as checkov 3.4.17: a count that a default in the same folder makes 0 leaves the resource out; a failed try() puts its text into the log on stderr;
# a file with a syntax error is named and has no rows; one it may not open ends the call with exit 2 (boom). On Linux it forks, and a forked
# process that is killed for lack of memory (big) takes its findings along with exit 0, while a call that is one process is killed itself. Not seen with that version: exit 0 without an answer (mute), a row without the file's path (nopath)
STUB = """import json, os, re, sys
a = sys.argv[1:]; fs = a[a.index("-f") + 1:a.index("-o")]; text = {f: open(f).read() for f in fs}
open(os.environ["LOG"], "a").write("call %d\\n" % len(fs))
off = {(os.path.dirname(f), v) for f in fs for v in re.findall(r'variable "(\\w+)" { default = false }', text[f])}
bad = []
for f in fs:
    c = re.search(r"count = var\\.(\\w+)", text[f])
    if "try(" in text[f]: print('WARNING Error in evaluate_try of argument x y\\n{"results": {}}\\n - invalid syntax', file=sys.stderr, flush=True)
    if "<<<" in text[f] or "variable" in text[f] or c and (os.path.dirname(f), c[1]) in off: continue
    bad.append({"check_id": "CKV_1", "check_name": "n", "file_line_range": [1, 1], **({} if "nopath" in f else {"file_abs_path": os.path.abspath(f)})})
if len(fs) > 1 and any("big" in f for f in fs):
    if os.environ.get("CHECKOV_PARALLELIZATION_TYPE") == "thread": os.kill(os.getpid(), 9)
    bad = [c for c in bad if not c["file_abs_path"].endswith(".tf")]
if any("mute" in f or "boom" in f for f in fs): sys.exit(2 if any("boom" in f for f in fs) else 0)
print(json.dumps({"check_type": "terraform", "results": {"failed_checks": bad, "parsing_errors": [os.path.abspath(f) for f in fs if "<<<" in text[f]]}}))
"""


def scan(files):
    """Review a commit that adds FILES; return the files that have a finding, the not-checked texts and the number of files of each checkov call."""
    with tempfile.TemporaryDirectory(prefix="ckone.") as t:
        t = Path(t).resolve()
        for d in ("bin", "repo", "home"):
            (t / d).mkdir()
        (t / "bin/checkov").write_text(f"#!{sys.executable}\n{STUB}")
        (t / "bin/checkov").chmod(0o755)
        env = dict(os.environ, HOME=str(t / "home"), XDG_CACHE_HOME=str(t / "home"), PATH=f"{t / 'bin'}:/usr/bin:/bin:/usr/sbin:/sbin", LOG=str(t / "log"), REVIEW_OFFLINE="1", DCR_USER_BIN="")
        for k in ("REVIEW_TEST_CMD", "CHECKOV_PARALLELIZATION_TYPE"):
            env.pop(k, None)
        git = lambda *a: subprocess.run(["git", "-C", str(t / "repo"), "-c", "user.name=t", "-c", "user.email=t@example.com", *a], check=True, capture_output=True)
        git("init", "-q")
        git("commit", "-q", "--allow-empty", "-m", "base")
        for n, s in files.items():
            (t / "repo" / n).parent.mkdir(exist_ok=True)
            (t / "repo" / n).write_text(s)
        git("add", "-A")
        git("commit", "-q", "-m", "files")
        r = subprocess.run(["bash", str(RC), "--base", "HEAD~1"], cwd=t / "repo", env=env, capture_output=True, text=True, timeout=110)
        rows = [x for x in json.loads(r.stdout[r.stdout.index("["):]) if x["tool"] == "checkov"]
        assert not [x for x in rows if "alone/" in json.dumps(x)], rows  # a copy's path never shows
        return sorted(x["file"] for x in rows if x["rule"] == "CKV_1"), [x["message"] for x in rows if x["rule"] == "not-checked"], [int(x[5:]) for x in (t / "log").read_text().splitlines()]


docker = {"Dockerfile": "FROM alpine\n"}
found, gaps, calls = scan({**docker, "net/main.tf": 'resource "a" "b" { count = var.on ? 1 : 0 }\n', "net/variables.tf": 'variable "on" { default = false }\n',
                           "x/log.tf": 'resource "a" "c" { d = try("x y\\n{}", "") }\n', "y/broken.tf": "<<<\n"})
assert found == ["Dockerfile", "net/main.tf", "x/log.tf"], (found, gaps, calls)
assert len(gaps) == 1 and "1 file(s)" in gaps[0] and "y/broken.tf" in gaps[0], gaps  # named once, not once more as a copy
assert calls == [9], calls  # still one call: five files and a copy of each of the four Terraform files
found, gaps, calls = scan({**docker, "Dockerfile.mute": "FROM alpine\n"})
assert found == ["Dockerfile"] and gaps == ["unparseable output"], (found, gaps, calls)
found, gaps, calls = scan({**docker, "Dockerfile.nopath": "FROM alpine\n"})
assert found == ["Dockerfile", "Dockerfile.nopath"] and not gaps, (found, gaps, calls)
found, gaps, calls = scan({**docker, "big.tf": 'resource "a" "d" {}\n'})
assert found == ["Dockerfile", "big.tf"] and not gaps, (found, gaps, calls)
found, gaps, calls = scan({"Dockerfile.nopath": "FROM alpine\n"})
assert found == ["Dockerfile.nopath"] and not gaps, (found, gaps, calls)
assert scan({"net/boom.tf": "x"}) == ([], ["exit 2"], [1])  # a single file is not asked a second time
print("ok: one checkov call, nothing hidden")
