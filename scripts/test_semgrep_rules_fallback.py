"""Where semgrep's JSON rules do not work out: a proxy that refuses the pack ends the wait at once, a semgrep that does not take JSON gets the YAML, and no plain download when the operator set semgrep's server or token. Stub semgrep and curl, no network."""
import json, os, subprocess, tempfile, venv
from pathlib import Path

RC = Path(os.environ.get("REVIEW_CHECKS") or Path(__file__).resolve().parents[1] / ".claude/skills/deep-code-review/scripts/review_checks.sh")
READER = """class YAML:
    def __init__(self, typ=None, pure=False): pass
    def load(self, h): return {"rules": []}
"""
SEMGREP = """import json, os, sys
a = sys.argv[1:]; cs = [a[i + 1] for i, x in enumerate(a) if x == "--config"]
open(os.environ["LOG"], "a").write(" ".join(cs) + "\\n")
if os.environ.get("NOJSON") and any(c.endswith(".json") for c in cs): sys.exit(7)
print(json.dumps({"results": [{"path": "app.py", "start": {"line": 1}, "check_id": os.path.basename(c), "extra": {"message": "m"}} for c in cs], "errors": [], "paths": {"scanned": ["app.py"]}}))
"""

with tempfile.TemporaryDirectory(prefix="sgback.") as t:
    t = Path(os.path.realpath(t))
    venv.create(t / "v", with_pip=False)
    py = t / "v/bin/python3"
    site = Path(subprocess.run([py, "-c", "import sysconfig; print(sysconfig.get_paths()['purelib'])"], capture_output=True, text=True, check=True).stdout.strip())
    (site / "ruamel/yaml").mkdir(parents=True)
    (site / "ruamel/yaml/__init__.py").write_text(READER)
    (t / "bin").mkdir()
    (t / "bin/semgrep").write_text(f"#!{py}\n{SEMGREP}")
    curl = t / "bin/curl"
    curl.write_text('#!/bin/sh\necho "$1" >>"$LOG.curl"\n[ -z "$PROXY" ] || { case " $* " in *" -w "*) printf %s "$PROXY" ;; esac; exit 56; }\nfor a; do case $a in */pack.yml) echo x >"$a" ;; esac; done\n')
    for f in (t / "bin/semgrep", curl): f.chmod(0o755)
    pack = t / "cache/dcr-tools/semgrep/p-default.yml"
    pack.parent.mkdir(parents=True)
    pack.write_text("rules:\n- id: x\n")
    repo = t / "repo"
    repo.mkdir()
    (repo / "app.py").write_text("x = 1\n")
    git = ["git", "-c", "user.email=t@example.com", "-c", "user.name=t"]
    for c in (["init", "-q", "."], ["add", "."], ["commit", "-qm", "i"]): subprocess.run([*git, *c], cwd=repo, check=True)

    def scan(cache, **more):
        """One scan: the rules with a finding, the not-checked texts, the file names of the rules in each semgrep call, and the first argument of each curl call."""
        log, clog = t / "log", t / "log.curl"
        log.write_text("")
        clog.write_text("")
        env = {**os.environ, "HOME": str(t), "PATH": f"{t}/bin:/usr/bin:/bin:/usr/sbin:/sbin", "LOG": str(log), "DCR_CACHE_ROOT": str(t / cache), "DCR_USER_BIN": "", "PERUN_HEAVY_DIR": str(t / "heavy")}
        for k in ("REVIEW_SEMGREP_CONFIG", "REVIEW_SEMGREP_REGISTRY", "REVIEW_OFFLINE", "SEMGREP_URL", "SEMGREP_APP_URL", "SEMGREP_APP_TOKEN"): env.pop(k, None)
        p = subprocess.run(["bash", str(RC), "--repo", str(repo), "--full"], env={**env, **more}, capture_output=True, text=True)
        rows = [r for r in json.loads(p.stdout) if r["tool"] == "semgrep"]
        return ({r["rule"] for r in rows} - {"not-checked"}, [r["message"] for r in rows if r["rule"] == "not-checked"],
                [[os.path.basename(c) for c in x.split()] for x in log.read_text().splitlines()], clog.read_text().split())

    assert scan("empty")[2:] == ([["rules.json", "pack.json"]], ["-q"])  # one download, without the user's .curlrc
    for code in ("401", "403", "407"):
        found, gaps, calls, _ = scan("empty", PROXY=code)
        assert found == {"rules.json"} and calls == [["rules.json"]] and len(gaps) == 1 and code in gaps[0], (code, found, gaps, calls)
    assert scan("empty", PROXY="000")[2] == [["rules.json", "default"]]  # any other fault: semgrep asks by itself, as before
    for k in ("SEMGREP_URL", "SEMGREP_APP_URL", "SEMGREP_APP_TOKEN"):
        assert scan("empty", **{k: "x"})[2:] == ([["rules.json", "default"]], []), k  # semgrep's own download knows the operator's server and token
    found, gaps, calls, _ = scan("cache", NOJSON="1")
    assert found == {"semgrep-taint", "p-default.yml"} and not gaps and calls == [["rules.json", "pack.json"], ["semgrep-taint", "p-default.yml"]], (found, gaps, calls)
    assert scan("cache", NOJSON="1", REVIEW_SEMGREP_REGISTRY="0")[2] == [["rules.json"], ["semgrep-taint"]]
print("ok: semgrep JSON rules, fallbacks")
