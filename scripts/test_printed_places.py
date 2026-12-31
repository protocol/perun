"""By place: no piece of a password in a row of dep_risk.py or in a Dockerfile row of kics, and the host in a row is the one that pip, npm and git
take. The rows are read before redact(), so that no pattern of it can hide a miss. The value holds dots, as JWT, GitLab and Vault tokens do: a piece
with a dot reads as a host name. Offline, made-up values. Run: python3 scripts/test_printed_places.py"""
import importlib.util
import json
import os
import shutil
import subprocess
import tempfile
import unittest
import unittest.mock

SCRIPTS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".claude", "skills", "deep-code-review", "scripts")
spec = importlib.util.spec_from_file_location("dep_risk", os.path.join(SCRIPTS, "dep_risk.py"))
dep_risk = importlib.util.module_from_spec(spec)
spec.loader.exec_module(dep_risk)
V = "Zq9ma.deup.123xy"
H = "h.example.com"
P, X = "p", "x-oauth-basic"  # other made-up password pieces, kept out of the literals so that the secret scan does not read them as sign-ins
NONE = [f"https://{V}@nexus/simple", f"https://{V}@nexus:8081/simple", f"https://{V}@localhost:8080/simple", f"https://{V}@[::1]/x", f"https://{V}@${{HOST}}/x",
        f"https://{V}:{X}@nexus/x.git", f"https://u:{P}@{V}@nexus/x", f"https://{H}?token=a@{V}", f"https://{H}?token={V}", f"https://nexus:8080//{V}/simple",
        f"https://nexus/a?u=https://{V}/x", f"https://{V} x@nexus/x", f"https://{V}#x@{H}/simple", f"https://{V} #x@{H}/simple", f"https://{V}#/x@{H}/simple", "https://evil.example.net?@registry.npmjs.org/x.tgz",
        "https://evil.example.net#@registry.npmjs.org/x.tgz", "https://evil.example.net\\@registry.npmjs.org/x.tgz", "https://nexus//registry.npmjs.org/x.tgz",
        "https://registry.npmjs.org%2Eevil.example.net/x.tgz", f"git+ssh://evil.example.net:{P}@{H}/x.git", f"https://{H}/simple -i https://evil.example.net/simple"]
HOST = [f"https://u:{V}@{H}/simple", f"https://{V}@{H}:8443/simple", f"https://u:{P}@{V}@{H}/simple", f"git+ssh://git@{H}:acme/{V}.git", f"https://{H}/{V}/x.tgz",
        f"https://{H}//{V}/x.tgz", f"https://{H}/x@{V}/x", f"git+https://${{USER}}:${{TOKEN}}@{H}/{V}"]
PIP = ["--index-url %s", "--index-url=%s", "--extra-index-url %s", "-i %s", "-e git+%s", "git+%s", "%s", "acme @ %s"]
SECTIONS = ("dependencies", "devDependencies", "optionalDependencies", "peerDependencies", "overrides", "resolutions")
RUN = [("From={{debian:12}}.Run={{", ""), ("from={{debian:12}}.{{run ", "}}"), ("FROM={{debian:12}}.RUN={{", "}}"), ("FROM={{debian:12}}.{{./login --token ", " && pip install acme}}"),
       ("FROM={{debian:12}}.{{/opt/venv/bin/pip install --index-url https://h.example.com/", "/simple acme}}"), ('FROM={{debian:12}}.{{"$X" ', "}}"), ("FROM={{debian:12}}.{{$T login ", "}}")]


class T(unittest.TestCase):
    def rows(self, path, text):
        """All rows for one manifest, as dep_risk.py makes them, without redact()."""
        out = []
        row = lambda f, ln, rule, t, left="": out.append((rule, t))  # noqa: E731
        if path == "package.json":
            with tempfile.TemporaryDirectory() as t:
                with open(os.path.join(t, path), "w", encoding="utf-8") as fh:
                    fh.write(text)
                dep_risk.pkg_json(os.path.join(t, path), "base", row)
        else:
            dep_risk.pip_line(path, 1, text, row, True)
        for rule, t in out:
            self.assertFalse([p for p in V.split(".") + ["registry.npmjs.org"] if p in t], f"{rule}: {t} <= {text}")
        return out

    def test_an_address_in_every_place(self):
        for a, host in [(a, "") for a in NONE] + [(a, f" from {H}") for a in HOST]:
            for p in PIP:
                ((_, t),) = self.rows("requirements.txt", p % a)
                if host:
                    self.assertIn(host + ":", t)
                else:
                    self.assertRegex(t, r"^(`[^`]+`|a dependency|acme): ")  # no host at all
            for s in SECTIONS:
                r = self.rows("package.json", json.dumps({s: {"acme": a, "acme-b": "npm:acme@" + a}}))
                self.assertIn(("vcs-or-url-dep", f"acme{host} ({s}): fetched from a git/URL/path source, outside registry integrity checks"), r)
            self.rows("package.json", json.dumps({"scripts": dict.fromkeys(("preinstall", "install", "postinstall", "prepare"), "curl " + a), "bundledDependencies": [a],
                                                  "overrides": {"acme@" + a: "latest"}, "resolutions": {"acme@" + a: "file:../" + V}}))

    def test_what_npm_reads_as_the_host_counts_in_the_key(self):
        """npm hands `git+ssh://x:y@host/p` to git as `x:y@host/p`, so git calls x: a swap there is a new finding in the repeat audit."""
        with unittest.mock.patch.dict(os.environ, REVIEW_ROW_KEY="1"):
            git, evil = (dep_risk.apart({}, ("row",), f"git+ssh://{u}@{H}/x.git") for u in ("git", f"evil.example.net:{P}"))
        self.assertNotEqual(git, evil)

    def test_a_short_source_is_named_and_a_commit_is_not(self):
        sha = "0123456789" * 4
        for spec, src in ((f"git+https://{H}/acme/lib.git@{sha}", f" from {H}"), (f"github:acme/lib#{sha}", " from github"),
                          (f"git+https://{sha}@{H}/acme/lib.git", f" from {H}")):
            r = self.rows("package.json", json.dumps({"dependencies": {"acme": spec}}))
            ((_, t),) = [x for x in r if x[0] == "vcs-or-url-dep"]
            self.assertIn(f"acme{src} (dependencies)", t)
            self.assertNotIn(sha[:8], t)

    def test_a_variable_before_the_address_has_no_host(self):
        ((_, t),) = self.rows("requirements.txt", f"--extra-index-url ${{X}} --index-url https://{H}/simple")
        self.assertTrue(t.startswith("`--extra-index-url`: "), t)  # the host belongs to the second option

    def test_a_path_is_not_named(self):
        for p in (f"file:../{V}", f"file://{V}/x", f"link:../{V}", f"../{V}"):
            self.assertIn("acme from a local path (de", self.rows("package.json", json.dumps({"dependencies": {"acme": p}}))[0][1])
        for p in (f"acme @ file://{V}/x", f"git+file://{V}/x", f"-e ./{V}"):
            self.rows("requirements.txt", p)

    def test_a_dockerfile_row_ends_at_the_instruction(self):
        """The hub with a stub kics. kics takes `FROM` as the file has it, and one query gives the command without the instruction name."""
        with tempfile.TemporaryDirectory() as t:
            repo, bin_ = os.path.join(t, "r"), os.path.join(t, "bin")
            os.makedirs(repo)
            os.makedirs(bin_)
            for x in ("python3", "jq", "git"):
                os.symlink(shutil.which(x), os.path.join(bin_, x))
            with open(os.path.join(bin_, "kics"), "w") as fh:
                fh.write('#!/bin/sh\nwhile [ $# -gt 0 ]; do [ "$1" != -o ] || cp "$KICS_JSON" "$2/results.json"; shift; done\nexit 50\n')
            os.chmod(os.path.join(bin_, "kics"), 0o755)
            env = dict(os.environ, PATH=f"{bin_}:/usr/bin:/bin", REVIEW_OFFLINE="1", TMPDIR=t, KICS_JSON=os.path.join(t, "k.json"))
            with open(env["KICS_JSON"], "w") as fh:
                json.dump({"queries": [{"query_name": f"q{i}", "severity": "LOW", "files": [{"file_name": "Dockerfile", "line": i + 1, "search_key": a + V + b}]}
                                       for i, (a, b) in enumerate(RUN)]}, fh)
            with open(os.path.join(repo, "Dockerfile"), "w") as fh:
                fh.write("FROM debian:12\n" + "RUN true\n" * len(RUN))
            for c in (("init", "-q"), ("commit", "-q", "--allow-empty", "-m", "base"), ("branch", "base"), ("add", "-A"), ("commit", "-qm", "image")):
                subprocess.run(["git", "-c", "user.email=t@example.com", "-c", "user.name=t", *c], cwd=repo, check=True, capture_output=True)
            p = subprocess.run(["bash", os.path.join(SCRIPTS, "review_checks.sh"), "--base", "base"], cwd=repo, env=env, capture_output=True, text=True)
            got = [(r["rule"], r["line"], r["message"]) for r in json.loads(p.stdout) if r["tool"] == "kics"]
            self.assertEqual([g[:2] for g in sorted(got)], [(f"q{i}", i + 1) for i in range(len(RUN))], p.stderr[-800:])
            for q in V.split("."):
                self.assertNotIn(q, p.stdout + p.stderr)


if __name__ == "__main__":
    unittest.main()
