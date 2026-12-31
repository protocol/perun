"""review_checks.sh runs ansible-lint and mobsfscan where the home folder cannot be written to or HOME is not set, and
ansible-lint under a character set that is not UTF-8. Stub scanners, no network."""
import json, os, subprocess, sys, tempfile
from pathlib import Path

RC = Path(os.environ.get("REVIEW_CHECKS") or Path(__file__).resolve().parents[1] / ".claude/skills/deep-code-review/scripts/review_checks.sh")

# Each stub does what the real tool does with its home folder. ansible-lint makes its folder or exits 3. mobsfscan
# starts semgrep, and reports an error in its JSON when $HOME/.semgrep cannot be made. BROKEN: the tool fails anyway.
STUB = """import json, os, sys
broken = os.path.exists(os.environ["STUBDIR"] + "/broken")
def sarif(rules): print(json.dumps({"runs": [{"results": [{"ruleId": r, "message": {"text": "m"}, "locations": [{"physicalLocation": {"artifactLocation": {"uri": "tasks/main.yml"}, "region": {"startLine": 1}}}]} for r in rules]}]}))
if os.path.basename(sys.argv[0]) == "ansible-lint":
    if "utf" not in (os.environ.get("LC_ALL") or os.environ.get("LC_CTYPE") or os.environ.get("LANG") or "").lower():
        print("ERROR: Ansible requires the locale encoding to be UTF-8", file=sys.stderr); sys.exit(1)
    if os.environ.get("NO_LC_ALL") and "LC_ALL" in os.environ: sys.exit(3)
    home = os.path.expanduser(os.environ.get("ANSIBLE_HOME") or "~/.ansible")
    try:
        os.makedirs(home + "/tmp", exist_ok=True)
        open(home + "/tmp/w", "w").close()
    except OSError:
        print("Unable to create local directories", file=sys.stderr); sys.exit(3)
    if broken: sys.exit(3)
    # "own": no other home was given; "installed": the person's collections are still found
    sarif(["own" if "ANSIBLE_HOME" not in os.environ else "installed" if os.path.exists(home + "/collections/here") else "bare"]); sys.exit(2)
errors = []
try:
    os.makedirs(os.environ["HOME"] + "/.semgrep", exist_ok=True)
except OSError as x:
    errors = ["Traceback: " + str(x)]
if broken: errors = ["Traceback: broken"]
print(json.dumps({"errors": errors, "results": {} if errors else {"own" if os.environ["HOME"].endswith("/home") else "run": {"metadata": {"severity": "WARNING", "description": "m"}, "files": [{"file_path": "A.java", "match_lines": [1, 1]}]}}}))
"""


def scan(writable, broken=False, **env):
    """The rows of one run over an Ansible task file and a mobile source file."""
    with tempfile.TemporaryDirectory(prefix="scanhome.") as t:
        t = Path(t).resolve()
        for d in ("bin", "repo/tasks", "home/.ansible/collections/here"):
            (t / d).mkdir(parents=True)
        for n in ("ansible-lint", "mobsfscan"):
            (t / "bin" / n).write_text(f"#!{sys.executable}\n{STUB}")
            (t / "bin" / n).chmod(0o755)
        if broken:
            (t / "broken").touch()
        repo = t / "repo"
        git = lambda *a: subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.com", *a], check=True, capture_output=True)
        git("init", "-q")
        git("commit", "-q", "--allow-empty", "-m", "base")
        (repo / "tasks/main.yml").write_text("- name: x\n  command: ls\n")
        (repo / "AndroidManifest.xml").write_text("<manifest/>\n")
        (repo / "A.java").write_text("class A {}\n")
        git("add", "-A")
        git("commit", "-q", "-m", "files")
        e = {"PATH": f"{t / 'bin'}:/usr/bin:/bin:/usr/sbin:/sbin", "HOME": str(t / "home"), "TMPDIR": str(t), "STUBDIR": str(t), "DCR_USER_BIN": "",
             "PERUN_HEAVY_DIR": str(t / "heavy"), "REVIEW_SEMGREP_REGISTRY": "0", "HTTP_PROXY": "http://127.0.0.1:0", "HTTPS_PROXY": "http://127.0.0.1:0", **env}
        e = {k: v for k, v in e.items() if v is not None}  # None: not set at all
        if not writable:  # a file where the tool wants a folder: not even root can write there
            (t / "home/.ansible/tmp").touch(), (t / "home/.semgrep").touch()
        r = subprocess.run(["bash", str(RC), "--base", "HEAD~1"], cwd=repo, env=e, capture_output=True, text=True, timeout=110)
        assert "[" in r.stdout, (r.returncode, r.stdout[-1500:], r.stderr[-2500:])
        assert (t / "home/.ansible/collections/here").is_dir(), "the run removed what is installed in the home folder"
        assert sorted(x.name for x in repo.iterdir()) == [".git", "A.java", "AndroidManifest.xml", "tasks"], "the run left a folder in the project"
        return json.loads(r.stdout[r.stdout.index("["):])


FAILED = []
# without HOME: a file, not a folder and not a free name, because root could write to those
line = next(l for l in RC.read_text(encoding="utf-8").splitlines() if l.startswith('[ -n "${HOME:-}" ]'))
home = subprocess.run(["bash", "-c", line + '; echo "$HOME"'], env={"PATH": "/usr/bin:/bin"}, capture_output=True, text=True).stdout.strip()
if os.path.isdir(home) or not os.path.exists(home):
    FAILED.append("HOME not set")
    print("FAIL - HOME not set: root could write below", home)
for name, writable, broken, ansible_rule, env in (("home cannot be written to", False, False, "installed", {}), ("home can be written to", True, False, "own", {}),
                                                  ("tools that fail anyway", False, True, "not-checked", {}), ("ANSIBLE_HOME with a ~", True, False, "installed", {"ANSIBLE_HOME": "~/.ansible"}),
                                                  ("C locale", True, False, "own", {"LC_ALL": "C"}), ("UTF-8 already", True, False, "own", {"LANG": "en_US.UTF-8", "NO_LC_ALL": "1"}),
                                                  ("HOME not set", True, False, "bare", {"HOME": None}), ("HOME empty", True, False, "bare", {"HOME": ""})):
    rows = scan(writable, broken, **env)
    for tool, rule in (("ansible-lint", ansible_rule), ("mobsfscan", "not-checked" if broken else "run" if not writable or env.get("HOME", "x") in (None, "") else "own")):
        got = sorted({r["rule"] for r in rows if r["tool"] == tool})
        if got != [rule]:
            FAILED.append(name)
            print(f"FAIL - {name}: {tool}: {got}, expected {[rule]}; {[r['message'] for r in rows if r['tool'] == tool][:2]}")

sys.exit(1) if FAILED else print("scanner home folder: all passed")
