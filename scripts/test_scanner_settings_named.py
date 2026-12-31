#!/usr/bin/env python3
"""Tests: review_checks.sh names a scanner's own settings file that is in the scan (one not-checked row per file, the
scanner still counts as run; a diff review names a changed one also when its scanner did not run), and org_audit_driver.py deletes what the shared list names. Stand-in scanners; no network."""
import json, os, subprocess, sys, tempfile

SCRIPTS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".claude", "skills", "deep-code-review", "scripts")
CHECKS, DRIVER = (os.path.join(SCRIPTS, n) for n in ("review_checks.sh", "org_audit_driver.py"))
CHANGE, PROJECT = "this change adds or edits", "the project's own settings"
STANDINS = {
    "shellcheck": "", "ruff": "echo '[]'", "hadolint": "echo '[]'", "trivy": "echo '{\"Results\":[]}'", "checkov": "echo '[]'", "tflint": "echo '{\"issues\":[],\"errors\":[]}'",
    "ansible-lint": "echo '{\"runs\":[{\"tool\":{\"driver\":{\"name\":\"a\"}},\"results\":[]}]}'",
}
GIT = ["git", "-c", "user.name=Jane Smith", "-c", "user.email=jane@example.com"]


def put(repo, files):
    for name, text in files.items():
        os.makedirs(os.path.dirname(os.path.join(repo, name)) or ".", exist_ok=True)
        with open(os.path.join(repo, name), "w") as f:
            f.write(text)


def commit(repo):
    subprocess.run(GIT + ["-C", repo, "add", "-A"], check=True)
    subprocess.run(GIT + ["-C", repo, "commit", "-qm", "c", "--allow-empty"], check=True)


def scan(t, env, base, change, delete=(), args=("--base", "HEAD~1"), **extra):
    """Commit `base`, then `change`, run the real script; return (rows of the settings text, stderr)."""
    repo = tempfile.mkdtemp(dir=t)
    subprocess.run(GIT + ["init", "-q", repo], check=True)
    put(repo, base), commit(repo), put(repo, change)
    for name in delete:
        os.remove(os.path.join(repo, name))
    commit(repo)
    r = subprocess.run(["bash", CHECKS, "--repo", repo, *args], capture_output=True, text=True, env=dict(env, **extra))
    assert r.returncode == 0, r.stderr
    rows = json.loads(r.stdout)
    named = sorted((x["tool"], x["file"], x["message"]) for x in rows if x["message"].startswith((CHANGE, PROJECT)))
    assert all(x["rule"] == "not-checked" for x in rows if x["message"].startswith((CHANGE, PROJECT)))
    return named, r.stderr, rows


def files(named):
    return [(t, f) for t, f, _ in named]


def main():
    with tempfile.TemporaryDirectory() as t:
        stub = os.path.join(t, "bin")
        put(stub, {n: f"#!/bin/sh\n{body}\n" for n, body in STANDINS.items()})
        for n in STANDINS:
            os.chmod(os.path.join(stub, n), 0o755)
        os.symlink(sys.executable, os.path.join(stub, "python3"))
        env = {"PATH": f"{stub}:/usr/bin:/bin", "HOME": t, "TMPDIR": t, "DCR_USER_BIN": "", "REVIEW_OFFLINE": "1"}
        sh = {"run.sh": "#!/bin/sh\necho hi\n"}
        edit = {"run.sh": "#!/bin/sh\necho ho\n"}

        named, err, _ = scan(t, env, sh, {**edit, ".shellcheckrc": "disable=SC2086\n"})  # new file
        assert files(named) == [("shellcheck", ".shellcheckrc")] and named[0][2].startswith(CHANGE), named
        assert "analyzers ran: shellcheck" in err and "not-checked row(s)" in err, err
        named, _, _ = scan(t, env, {**sh, ".shellcheckrc": "a\n"}, {**edit, ".shellcheckrc": "b\n"})  # edited
        assert files(named) == [("shellcheck", ".shellcheckrc")], named
        named, _, _ = scan(t, env, {**sh, ".shellcheckrc": "a\n"}, edit, delete=[".shellcheckrc"])  # deleted
        assert named == [], named
        named, _, _ = scan(t, env, {**sh, ".shellcheckrc": "a\n"}, edit)  # unchanged, diff review
        assert named == [], named
        named, _, _ = scan(t, env, sh, {**edit, "a/b/.shellcheckrc": "a\n"})  # subfolder
        assert files(named) == [("shellcheck", "a/b/.shellcheckrc")], named
        named, _, _ = scan(t, env, sh, {**edit, ".ShellCheckRC": "a\n"})  # some disks ignore the letter case
        assert files(named) == [("shellcheck", ".ShellCheckRC")], named
        named, _, _ = scan(t, env, {**sh, ".shellcheckrc": "a\n"}, {}, args=("--full",))  # full audit
        assert files(named) == [("shellcheck", ".shellcheckrc")] and named[0][2].startswith(PROJECT), named
        named, _, _ = scan(t, env, {}, {".hadolint.yaml": "ignored: []\n"})  # scanner without work: a diff review still says so
        assert files(named) == [("hadolint", ".hadolint.yaml")] and "did not run here" in named[0][2], named
        sys.path.insert(0, SCRIPTS)
        import audit_sweep
        assert named[0][2] in audit_sweep.SETTINGS, named
        named, _, _ = scan(t, env, {".hadolint.yaml": "ignored: []\n"}, sh)  # unchanged settings
        assert named == [], named
        named, _, _ = scan(t, env, {}, {".hadolint.yaml": "ignored: []\n"}, args=("--full",))  # a whole-project scan: as before
        assert named == [], named
        named, _, _ = scan(t, env, {}, {"Dockerfile": "FROM a:1\n", ".hadolint.yaml": "ignored: []\n"})
        assert ("hadolint", ".hadolint.yaml") in files(named), named

        play = {"playbook.yml": "- hosts: all\n  tasks: []\n"}
        named, _, rows = scan(t, env, {}, {**play, ".ansible-lint": "skip_list: []\n"}, REVIEW_TEST_CMD="true")
        assert not [n for n in named if n[0] == "ansible-lint"], named  # the row on its changed config is the only one
        assert len([x for x in rows if x["tool"] == "ansible-lint"]) == 1, rows
        named, _, _ = scan(t, env, {**play, ".ansible-lint": "skip_list: []\n"}, {}, args=("--full",), REVIEW_TEST_CMD="true")
        assert files([n for n in named if n[0] == "ansible-lint"]) == [("ansible-lint", ".ansible-lint")], named
        named, _, _ = scan(t, env, {}, {".ansible-lint": "skip_list: []\n"})  # no work, so no row of its own
        assert files(named) == [("ansible-lint", ".ansible-lint")], named
        _, _, rows = scan(t, env, {}, {**play, ".config/ansible-lint.yml": "skip_list: []\n"})  # left out: its own row only
        assert len([x for x in rows if x["tool"] == "ansible-lint"]) == 1, rows
        tf = {"main.tf": "variable \"a\" {}\n", "x/main.tf": "variable \"b\" {}\n", "x/.tflint.hcl": "\n"}
        named, _, rows = scan(t, env, {}, tf)
        assert not [n for n in named if n[0] == "tflint"], named  # tflint names the folder it leaves out itself
        assert len([x for x in rows if x["tool"] == "tflint" and x["rule"] == "not-checked"]) == 1, rows
        named, _, _ = scan(t, env, {}, {"x/.tflint.hcl": "\n"})  # no work, so no row of its own
        assert files(named) == [("tflint", "x/.tflint.hcl")], named
        _, _, rows = scan(t, env, {}, {"main.tf": tf["main.tf"], ".checkov.yaml": "a: b\n"})  # left out because of its settings: its own row only
        assert len([x for x in rows if x["tool"] == "checkov"]) == 1, rows

        ruff = "[project]\nversion = '1'\n[tool.ruff]\nline-length = 90\n"
        cases = [({}, ruff, 1), ({}, "[project]\nname = 'ruff'\n", 0), ({"pyproject.toml": ruff}, ruff.replace("90", "99"), 1)]
        if sys.version_info >= (3, 11):  # older ones cannot read TOML and go by the text "[tool.ruff"
            cases += [({"pyproject.toml": ruff}, ruff.replace("'1'", "'2'"), 0), ({}, "[ tool.ruff.lint ]\nignore = ['F']\n", 1)]
        for base, new, rows in cases:
            named, _, _ = scan(t, env, base, {"a.py": "x = 1\n", "pyproject.toml": new})
            assert files(n for n in named if n[0] == "ruff") == [("ruff", "pyproject.toml")] * rows, (new, named)

        driver(t)
    sweep()
    print("PASS: scanner settings files are named")


def sweep():
    """The recurring sweep counts such a row but never holds a repository back for it."""
    sys.dont_write_bytecode = True
    sys.path.insert(0, SCRIPTS)
    import audit_sweep
    with open(CHECKS) as f:
        script = f.read()
    for text in audit_sweep.SETTINGS:
        assert f'smsg="{text}"' in script, text
        row = {"tool": "trivy", "file": "trivy.yaml", "line": 0, "rule": "not-checked", "message": text, "text": "not-checked: " + text}
        audit_sweep.scan1 = lambda *a, row=row: [dict(row)]
        out = audit_sweep.scan("repo", None, True)
        assert out[2] == 1 and not out[3] and not out[5], out


def driver(t):
    """Every name of the list (at the root; any-folder names also below) is gone from the tree the audit scans."""
    with open(os.path.join(SCRIPTS, "scanner_settings.tsv")) as f:
        rows = [line.rstrip("\n").split("\t") for line in f if not line.startswith("#")]
    today = {".gitleaks.toml", ".gitleaks-allow", ".gitleaksignore", ":(icase).semgrep.yml", ":(icase).semgrep", ".semgrepignore",
             ".trivyignore", "trivy.yaml", ".checkov.yaml", ".checkov.yml", ".hadolint.yaml", ".hadolint.yml", "zizmor.yml",
             ".github/zizmor.yml", ".trufflehogignore"}
    assert today <= {r[1] for r in rows} and ":(glob)**/osv-scanner.toml" in {r[1] for r in rows}
    names, kept = {}, set()
    for row in rows:
        spec = row[1]
        name = spec.replace(":(icase)", "").replace(":(glob)**/", "")
        for n in [name] + (["sub/" + name] if "**/" in spec else []):
            if len(row) > 2:
                kept.add(n)
            else:
                names[n] = "x\n"
    assert {"deny.toml", ".github/actionlint.yaml"} <= kept  # without them each crate and each job on an own runner is a false finding
    names.pop(".semgrep")  # a folder or a file; .semgrep.yml stands for it
    src, bare = os.path.join(t, "src"), os.path.join(t, "acme", "a.git")
    subprocess.run(GIT + ["init", "-q", src], check=True)
    put(src, {**names, **{k: "x\n" for k in kept}, "a.txt": "a\n"}), commit(src)
    subprocess.run(["git", "clone", "-q", "--bare", src, bare], check=True)
    stub, log, repos = (os.path.join(t, n) for n in ("stub.sh", "log", "repos"))
    put(t, {"stub.sh": '#!/bin/sh\ngit -C "$2" ls-files >"$STUB_LOG"\necho "[]"\n', "repos": "acme/a\n"})
    os.chmod(stub, 0o755)
    env = dict(os.environ, ORG_AUDIT_BASE_URL="file://" + t, ORG_AUDIT_REVIEW_CHECKS=stub, STUB_LOG=log)
    env.pop("ORG_AUDIT_TOKEN", None)
    r = subprocess.run([sys.executable, DRIVER, "--repos", repos, "--out", os.path.join(t, "out")], capture_output=True, text=True, env=env)
    assert r.returncode == 0, r.stdout + r.stderr
    with open(log) as f:
        assert set(f.read().split()) == kept | {"a.txt"}
    put(t, {"page/summary-2026-01-01.tsv": "repo\tstatus\t\nacme/a\tOK\t0\t-\n", "page/acme__a-2026-01-01.json": json.dumps([{"tool": "ruff", "file": "pyproject.toml", "rule": "not-checked", "message": PROJECT}])})
    r = subprocess.run([sys.executable, "-B", "-c", "import org_audit_driver as d, sys; print(d.load(sys.argv[1])[1]['acme/a']['state'])", os.path.join(t, "page")], capture_output=True, text=True, cwd=SCRIPTS)
    assert r.stdout == "fully\n", r  # that page counts no lint rows


if __name__ == "__main__":
    main()
