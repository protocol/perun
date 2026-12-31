"""review_checks.sh hands semgrep its rules as JSON (its YAML reader takes seconds per call): same rule ids, the pack read anew by every scan, YAML again on any error. Stub semgrep, no network."""
import json, os, subprocess, tempfile, venv
from pathlib import Path

RC = Path(os.environ.get("REVIEW_CHECKS") or Path(__file__).resolve().parents[1] / ".claude/skills/deep-code-review/scripts/review_checks.sh")
READER = """import os
class YAML:
    def __init__(self, typ=None, pure=False): pass
    def load(self, h):
        open(os.environ["LOG"], "a").write("read " + os.path.basename(h.name) + "\\n")
        if os.environ.get("BROKEN"): raise ValueError
        return {"rules": [{"id": "r-" + os.path.basename(h.name)}]}
"""
# as semgrep: each local config's rule ids start with the dotted folder of that file
SEMGREP = """import json, os, re, sys
a = sys.argv[1:]; cs = [a[i + 1] for i, x in enumerate(a) if x == "--config"]; ids = []
open(os.environ["LOG"], "a").write("call " + " ".join(cs) + "\\n")
for c in cs:
    if c.endswith(".json"): ids += [re.sub(r"[^a-zA-Z0-9._-]", "", ".".join(c.split("/")[:-1]).lstrip("./") + ".") + r["id"] for r in json.load(open(c))["rules"]]
print(json.dumps({"results": [{"path": "app.py", "start": {"line": 1}, "check_id": i, "extra": {"message": "m"}} for i in ids], "errors": [], "paths": {"scanned": ["app.py"]}}))
"""

with tempfile.TemporaryDirectory(prefix="sgjson.") as t:
    t = Path(os.path.realpath(t))
    venv.create(t / "v", with_pip=False)
    py = t / "v/bin/python3"
    site = Path(subprocess.run([py, "-c", "import sysconfig; print(sysconfig.get_paths()['purelib'])"], capture_output=True, text=True, check=True).stdout.strip())
    (site / "ruamel/yaml").mkdir(parents=True)
    (site / "ruamel/yaml/__init__.py").write_text(READER)
    (t / "bin").mkdir()
    (t / "bin/semgrep").write_text(f"#!{py}\n{SEMGREP}")
    (t / "bin/semgrep").chmod(0o755)
    pack = t / "cache/dcr-tools/semgrep/p-default.yml"
    pack.parent.mkdir(parents=True)
    pack.write_text("rules:\n- id: x\n")
    os.utime(pack, (1_000_000, 1_000_000))
    repo = t / "repo"
    repo.mkdir()
    (repo / "app.py").write_text("x = 1\n")
    git = ["git", "-c", "user.email=t@example.com", "-c", "user.name=t"]
    for c in (["init", "-q", "."], ["add", "."], ["commit", "-qm", "i"]): subprocess.run([*git, *c], cwd=repo, check=True)

    def scan(**more):
        log = t / "log"
        log.write_text("")
        env = {**os.environ, "PATH": f"{t}/bin:/usr/bin:/bin:/usr/sbin:/sbin", "LOG": str(log), "DCR_CACHE_ROOT": str(t / "cache"), "DCR_USER_BIN": "", "PERUN_HEAVY_DIR": str(t / "heavy"), **more}
        for k in ("REVIEW_SEMGREP_CONFIG", "REVIEW_SEMGREP_REGISTRY", "REVIEW_OFFLINE"):
            if k not in more: env.pop(k, None)
        p = subprocess.run(["bash", str(RC), "--repo", str(repo), "--full"], env=env, capture_output=True, text=True)
        rules = {r["rule"] for r in json.loads(p.stdout) if r["tool"] == "semgrep"}
        lines = log.read_text().splitlines()
        return rules, [x for x in lines if x.startswith("read p-default")], [x[5:].split() for x in lines if x.startswith("call ")][0]

    rules, read, cfg = scan()
    assert {"r-p-default.yml", "r-js.yml"} <= rules and not [r for r in rules if "sgjson" in r], rules  # both sources, no path in an id
    assert len(read) == 1 and all(c.endswith(".json") for c in cfg), (read, cfg)
    assert len(scan()[1]) == 1 and os.listdir(pack.parent) == [pack.name], "no copy beside the pack: it could outlive the pack and hide its new rules"
    cfg = scan(BROKEN="1")[2]
    assert cfg[0].endswith("semgrep-taint") and cfg[1] == str(pack) and os.listdir(pack.parent) == [pack.name], cfg  # any error: the YAML, nothing left behind
    (repo / "p").mkdir()
    (repo / "p/default").write_text("rules: []\n")
    curl = t / "bin/curl"
    curl.write_text("#!/bin/sh\nfor a; do case $a in */pack.yml) echo x >$a; exit 0 ;; esac; done\nexit 1\n")
    curl.chmod(0o755)
    rules, _, cfg = scan(DCR_CACHE_ROOT=str(t / "empty"))
    assert "r-pack.yml" in rules and all(c.endswith(".json") for c in cfg), (rules, cfg)  # no saved pack: downloaded once
    curl.write_text("#!/bin/sh\nexit 22\n")
    cfg = scan(DCR_CACHE_ROOT=str(t / "empty"))[2]
    assert cfg[0].endswith(".json") and cfg[1] == "p/default" and os.listdir(repo / "p") == ["default"], cfg  # no download: the registry by name, never a file of the repository
    assert len(scan(REVIEW_SEMGREP_REGISTRY="0")[2]) == 1
    own = t / "own.yml"
    own.write_text("rules: []\n")
    assert scan(REVIEW_SEMGREP_CONFIG=str(own))[2] == [str(own)], "the operator's rules stay as they are"
print("ok: semgrep gets JSON rules with the same ids")
