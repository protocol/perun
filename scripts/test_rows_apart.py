#!/usr/bin/env python3
"""What a row of dep_risk.py or kics leaves out (an address, a command) is still counted, and a swapped one is still new in the repeat audit. The real scripts with a stub kics, offline, made-up values. Run: python3 scripts/test_rows_apart.py"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

S = Path(__file__).resolve().parent.parent / ".claude/skills/deep-code-review/scripts"
V = "Zq9ma.deup.123xy"  # a made-up password, kept out of the literals so that the secret scan does not read it as a sign-in
H = "h.example.com"
# as kics 2.2.3 answers: the whole command in one line at the line where it starts, and line 1 for a command with a variable
KICS = r'''#!/usr/bin/env python3
import json, re, sys
t = open("Dockerfile").read()
f = [{"file_name": "Dockerfile", "line": 1 if "$" in m[0] else t[:m.start()].count("\n") + 1, "search_key": "FROM={{debian:12}}.RUN={{%s}}" % re.sub(r"\\\n", "", c)}
     for m in re.finditer(r"^RUN ((?:.*\\\n)*.*)", t, re.M) for c in m[1].split(" ;; ")]
json.dump({"queries": [{"query_name": "q", "severity": "LOW", "files": f}]}, open(sys.argv[sys.argv.index("-o") + 1] + "/results.json", "w"))
sys.exit(40)
'''


class Apart(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.t, self.r = Path(t.name), Path(t.name, "r")
        bin_ = self.t / "bin"
        bin_.mkdir()
        for x in ("python3", "jq", "git"):
            (bin_ / x).symlink_to(shutil.which(x))
        (bin_ / "kics").write_text(KICS)
        (bin_ / "kics").chmod(0o755)
        self.env = {"HOME": t.name, "TMPDIR": t.name, "PATH": f"{bin_}:/usr/bin:/bin", "REVIEW_OFFLINE": "1", "REVIEW_LEASE_WAIT": "0", "PERUN_HEAVY_DIR": t.name + "/heavy"}
        subprocess.run(["git", "init", "-q", str(self.r)], check=True)

    def commit(self, files, *how):
        for n, x in files.items():
            (self.r / n).write_text(x)
        for a in (["add", "-A"], ["-c", "user.email=t@example.com", "-c", "user.name=t", "commit", "-qm", "c", *how]):
            subprocess.run(["git", "-C", str(self.r), *a], check=True, capture_output=True)

    def run_(self, *cmd, stdin="", **env):
        return subprocess.run([str(c) for c in cmd], cwd=self.r, env=dict(self.env, **env), input=stdin, capture_output=True, text=True, timeout=300)

    def test_a_swap_is_new_in_the_repeat_audit(self):
        def files(step="acme", flags="", dev="acme", who="bot:one", last="", key="acme"):
            return {"requirements.txt": f"acme @ https://{H}/get?key={key}-1.0.tar.gz\n",
                    "Dockerfile": f"FROM debian:12\nARG V=3.0\nRUN apt-get update && \\\n  pip install {step} && \\\n  curl https://{who}@{H}/x\nRUN pip install {flags}flask==${{V}}\n{last}",
                    "package.json": json.dumps({"dependencies": {"acme": f"git+https://{who}@{H}/acme/lib.git"}, "devDependencies": {"acme": f"git+https://{who}@{H}/{dev}/dev.git"}}, indent=1)}

        def sweep():
            r = self.run_(sys.executable, S / "audit_sweep.py", "--state", self.t / "s.json", "--local", self.r)
            return sorted(x.split("\t")[3] for x in r.stdout.splitlines() if re.search("\t(dep-risk|kics)\t", x))
        self.commit(files())
        self.assertEqual(sweep(), ["q", "q", *["vcs-or-url-dep"] * 3])
        self.assertEqual(sweep(), [])
        for what, new in ((dict(step="acrne"), ["q"]), (dict(flags="--index-url https://pypi.evil.example.net/simple "), ["q"]), (dict(dev="mallory"), ["vcs-or-url-dep"]),
                          (dict(key="evil"), ["vcs-or-url-dep"]),  # named like a secret, and still the file that is fetched
                          (dict(who="evil.example.net?"), ["q", "vcs-or-url-dep", "vcs-or-url-dep"]), (dict(who="bot:$(evil)"), ["q", "vcs-or-url-dep", "vcs-or-url-dep"]),  # another host, a command
                          (dict(last="USER app\n"), []), (dict(who="bot:two"), [])):  # another line, a renewed sign-in: nothing new
            with self.subTest(what):
                self.commit(files(**what), "--amend")
                self.assertEqual(sweep(), new)

    def test_an_equal_row_is_counted(self):
        """The hub prints equal rows once. Rows that are equal only because their text is left out stay, and nothing of the text is shown."""
        self.commit({"README": "x\n"})
        self.run_("git", "branch", "base")
        self.commit({"Dockerfile": f"FROM debian:12\nRUN pip install acme ;; curl https://bot:{V}@{H}/x\n",
                     "requirements.txt": f"--index-url https://bot:\\\n{V}@{H}/simple\nacme==1.0\n"})
        p = self.run_("bash", S / "review_checks.sh", "--base", "base")
        rows = [(r["tool"], r["line"], r["message"]) for r in json.loads(p.stdout) if r["tool"] in ("kics", "dep-risk")]
        self.assertCountEqual(rows, [
            ("kics", 2, "LOW: FROM={{debian:12}}.RUN"), ("kics", 2, "LOW: FROM={{debian:12}}.RUN (no. 2 here)"),
            ("dep-risk", 1, "`--index-url`: a package index override; a same-named package on a public index can win over a private one"),
            ("dep-risk", 2, "a dependency: no == pin, any release installs")], p.stderr[-800:])
        self.assertNotIn(V[:4], p.stdout + p.stderr)

    def test_a_password_over_two_lines(self):
        """pip joins a line that ends in a backslash with the next one. Read before redact(), so that no pattern of it can hide a miss."""
        pairs = [f"{form}{a[:i]}\\\n{a[i:]}\n" for form in ("--index-url ", "-i ", "acme @ ", "acme @ git+", "-e git+", "")
                 for a in (f"https://bot:{V}@{H}/x", f"https://{V}@{H}/x") for i in range(1, len(a))]
        self.r.joinpath("requirements.txt").write_text("\n".join(pairs))
        p = self.run_(sys.executable, "-c", "import sys; sys.path.insert(0, sys.argv.pop(1)); import dep_risk; dep_risk.redact = str; dep_risk.main()", S, stdin="requirements.txt\n")
        rows = [x.split("\t") for x in p.stdout.splitlines()]
        self.assertEqual({int(r[1]) for r in rows if int(r[1]) % 3 == 1}, set(range(1, 3 * len(pairs), 3)), "each address has its row")
        self.assertEqual([r for r in rows if any(V[i:i + 4] in r[3] for i in range(len(V) - 3))], [])

    def test_a_mistyped_name_after_a_backslash(self):
        """pip joins the two lines, so the name counts; the word can be a piece of a password, so it is not shown."""
        self.r.joinpath("requirements.txt").write_text("\\\nreqeusts==2.0\n")
        p = self.run_(sys.executable, S / "dep_risk.py", stdin="requirements.txt\n")
        self.assertIn("\t2\ttyposquat-near\ta name on this line is one edit from the popular package requests;", p.stdout)
        self.assertNotIn("reqeusts", p.stdout)


if __name__ == "__main__":
    unittest.main()
