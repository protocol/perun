#!/usr/bin/env python3
"""No sign-in inside an address reaches the output of dep_risk.py or of review_checks.sh. The token is made up; no network."""
import glob, importlib.util, json, os, shutil, subprocess, sys, tempfile, time, unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(HERE, "..", ".claude/skills/deep-code-review/scripts")
spec = importlib.util.spec_from_file_location("dep_risk", os.path.join(SCRIPTS, "dep_risk.py"))
dr = importlib.util.module_from_spec(spec)
sys.dont_write_bytecode = True
spec.loader.exec_module(dr)
TOKEN = "madeup" + "Zq7Lm2Vx9Kd4" + "Rt8Wp3Hs6Nb1"
PIECES = ("madeup", "Zq7Lm2", "Vx9Kd4", "Rt8Wp3", "Hs6Nb1")
HOST = "packages.example.com"
FILES = {
    "run.sh": f"for i in 1; do echo; done https://jane:{TOKEN}@{HOST}/x\n",  # `bash -n` quotes the address: only the hub's closing step hides it
    "requirements.txt": (f"--index-url https://jane:{TOKEN}@{HOST}/simple\n--extra-index-url https://{TOKEN}@{HOST}/simple\n"
                         f"-i https://jane:pw@{TOKEN}@{HOST}/simple\n"
                         f"git+https://{TOKEN}@{HOST}/acme/lib.git\nacme @ git+https://jane:{TOKEN}@{HOST}/acme/acme.git\n"
                         f"--index-url https://a-rather-long-user-name-for-the-build:{TOKEN}@{HOST}/simple\n"
                         f"-i https://{HOST}/simple?TOKEN={TOKEN}\n"),
    "package.json": json.dumps({"dependencies": {"acme-lib": f"git+https://{TOKEN}:x-oauth-basic@{HOST}/acme/lib.git",
                                                 "acme-tgz": f"https://{HOST}/a.tgz?private_token={TOKEN}"},
                                "scripts": {"preinstall": f"npm set //{HOST}/:_password={TOKEN}",
                                            "postinstall": f"curl https://{'u' * 30}:{TOKEN}@{HOST}/x"}}, indent=1),
}


VALUE = "made" + "up" + "123"
# forms that must go (%s is the made-up value) and texts that must stay
GONE = ["https://u:%s@h/a", "https://%s@h/a@v1", "git+https://u:%s@h/a.git@v1#egg=x", "--index-url https://u:%s@h/simple", "https://u:%s@h:8443/x?y=1", "postgres://app:%s@db.example.com/x", "redis://:%s@cache:6379/0", r"https:\/\/u:%s@h\/a",
        "https://u:p@%s@h/a", "//r.example.com/:_authToken=%s", "//r.example.com/:_auth=%s", "//r.example.com/:_password=%s", "//r.example.com/:_password = %s", "_authToken=%s", "_auth = %s", '"_authToken": "%s"', "'_auth': '%s'", '_password="%s"',
        "npm config set //r.example.com/:_authToken %s", "npm config set _authToken=%s", "https://h/x?token=%s", "https://h/x?private_token=%s", "https://h/x?TOKEN=%s", "https://h/x?a=1&api_key=%s", "https://h/x?api-key=%s", "https://h/x?apikey=%s",
        "https://h/x?key=%s", "https://h/x?sig=%s", "https://h/x?auth=%s", "https://h/x?secret_key=%s", "https://h/x?access_key=%s", "https://h/x?accessKey=%s", "https://h/cb#access_token=%s", "https://h/x?client_secret=%s&y=1", "https://h/x?X-Amz-Signature=%s",
        "https://h/x?X-Amz-Security-Token=%s", "https://h/x?pwd=%s", "https://h/x?passwd=%s", "https://h/x?a=1&amp;token=%s", r"https://h/x?a=1\u0026token=%s", "Server=db;Password=%s", "Server=db;User Id=sa;Password=%s;Encrypt=true", "Server=db;Pwd=%s",
        "https://h/x?token_v2=%s", 'x="https://h/x?token=%s"', "https://h/x?password='%s'", "Endpoint=sb://h/;SharedAccessKey=%s"]
KEEP = ["requires_auth=False", "needs_auth = True", "db_password = os.environ['X']", "http_auth=(user, pw)", "use_auth=use_auth", "def f(basic_auth=None)", "self._auth = auth", "this._auth=auth", "obj._authToken = t", "self._password = password", "x._password: str",
        "if _password == x:", "_auth(request)", "def _auth(self, x):", "from x import _auth, y", "?page=2&sort_key=name", "x ? key=1 : 2", "map[key]=v",
        "a; token = x", "for (i=0;i<n;i++)",
        "https://$(cat f)@h/a", "git@github.com:a/b.git", '{"url":"https://a.example.com","mail":"jane@example.com"}', "https://a.example.com/@scope/pkg", "https://a.example.com/x/@v/list",
        "// see jane@example.com", "/* @see https://a.example.com */", "import x from '//cdn.example.com/a.js'", "[a](https://a.example.com) (jane@example.com)", r"C:\\share\x@y", "@media (min-width:1px)", "npm install @scope/pkg@1.2.3",
        "https://a.example.com/x?monkey=1&keyboard=2", "https://a.example.com/x?design=1", "?tokens", "#token-list", "color: #passwd"]
SLOW = {"blankless": "a" * 2_000_000, "//": "//" * 100_000, "{{": "//" + "{{" * 100_000, "{{x": "//" + "{{x " * 100_000, "?token": "?token" * 100_000, "?token run": "?" + "token" * 200_000, "?token=": "?token=" * 100_000, "@": "//" + "@" * 200_000, ":": "//" + "a:" * 200_000 + "@", "_auth": "_auth" * 200_000,
                "_auth ": "_auth " * 200_000, ":_auth": ":_auth " * 200_000, "#a": "#" + "a-" * 400_000, "${": "?token=" + "${a" * 200_000, "<": "?token=" + "<a" * 200_000, "$(": "?token=" + "$(a" * 200_000, "u0026": "\\u0026" * 200_000}


class T(unittest.TestCase):
    """redact(), dep_risk.py and the hub."""

    def test_names_placeholders_and_quotes(self):
        """Every secret-named parameter and npm setting goes in any case; placeholders, usual names and quoted neighbours stay."""
        go = ["?private_token=", "?TOKEN=", "&Access_Token=", "?password=", "?db_passwd=", "?client_secret=", "?key=", "?sig=", "?auth=", "?api_key=",
              "?apikey=", "?x-api-key=", "?X-Amz-Signature=", ":_password=", ":_authtoken=", "_auth = ", "_authToken=", '_password="', "_AUTH="]
        for name in go:
            with self.subTest(name=name):
                name = ":" + name.lstrip(":") if name.lstrip(":").startswith("_") else name  # an npm setting starts a name
                out = dr.redact(f"//h.example.com/a{name}{TOKEN} end")
                self.clean(out, "redact")
                self.assertEqual(out, f"//h.example.com/a{name}*** end")
        for a in (f"https://h/x?a=1&amp;token={TOKEN}", f"Server=db;Password={TOKEN}", f"_auth={TOKEN}", f"//registry.example.com/:_authToken={TOKEN}", f":_password={TOKEN}", f"`_auth = {TOKEN}`"):
            with self.subTest(a=a):
                self.clean(dr.redact(a), "redact")
        for a in (f"user:{TOKEN}@h", f"{TOKEN}@h", f"u:a@{TOKEN}@h", f"u:a%40{TOKEN}@h",
                  f"x-access-token:{TOKEN}@h", f"oauth2:{TOKEN}@h"):
            for url in (f"https://{a}/x", f"git+ssh://{a}/x", f"HTTPS://{a}/x", f"https://git@h/y https://{a}/x"):
                with self.subTest(url=url):
                    self.clean(dr.redact(url), "redact")
        stay = [
                 '{"url":"https://a.example.com","mail":"jane@example.com"}', "`https://a.example.com`,jane@example.com", "jane@example.com",
                 "@acme/package", "https://h:8080/x", "// see jane@example.com", "?monkey=1&design=2&author=3", "my_auth == other",
                 "requires_auth=False", "needs_auth = True", "def f(basic_auth=None)", "db_password = os.environ['X']", "use_auth=use_auth",
                 "http_auth=(user, pw)", "; token = x", "; token= x", "app.auth._password=x", "x-_auth=1"]
        for a in stay:
            with self.subTest(a=a):
                self.assertEqual(dr.redact(a), a)

    def test_long_input_is_quick(self):
        """Lines of up to 2 MB of each awkward shape take under 5 seconds."""
        for name, text in SLOW.items():
            with self.subTest(name=name):
                t = time.time()
                dr.redact(text)
                self.assertLess(time.time() - t, 5)

    def test_every_listed_form(self):
        """Each secret form loses its value; each harmless text comes back unchanged."""
        for a in GONE:
            with self.subTest(a=a):
                self.assertNotIn(VALUE, dr.redact(a.replace("%s", VALUE)))
        for a in KEEP:
            with self.subTest(a=a):
                self.assertEqual(dr.redact(a), a)

    def test_what_is_taken_out_and_what_stays(self):
        """Sign-ins and token values go; `git@` and pure placeholders stay."""
        for a, b in ((f"https://jane:{TOKEN}@h/x", "https://***@h/x"), (f"ssh://{TOKEN}@h", "ssh://***@h"), (f"//a@b@{TOKEN}@h/@s", "//***@h/@s"),
                     (f"https://h/x?token={TOKEN}&a=1", "https://h/x?token=***&a=1"), (f"//h/:_authToken={TOKEN}", "//h/:_authToken=***"),
                     (f"https://git:{TOKEN}@h", "https://***@h"), (f"https://{{{{x {TOKEN}@h", f"https://{{{{x {TOKEN}@h")):
            with self.subTest(a=a):
                self.assertEqual(dr.redact(a), b)
        for a in ("git@github.com:acme/a.git",
                  "https://user-less.example.com/@acme/a", "jane@example.com"):
            with self.subTest(a=a):
                self.assertEqual(dr.redact(a), a)

    def clean(self, text, where):
        """No piece of the token is in `text`."""
        self.assertFalse([p for p in PIECES if p in text], f"token in {where}: {text[:2000]}")

    def test_dep_risk_and_the_hub_print_no_piece_of_it(self):
        """stdout, stderr, --short and leads.json of the hub, and dep_risk.py's own output."""
        with tempfile.TemporaryDirectory() as t:
            repo, bin_ = os.path.join(t, "r"), os.path.join(t, "bin")
            os.makedirs(repo)
            os.makedirs(bin_)
            for x in ("python3", "jq", "git"):
                os.symlink(shutil.which(x), os.path.join(bin_, x))

            def git(*a):
                subprocess.run(["git", "-c", "user.email=t@example.com", "-c", "user.name=t", *a], cwd=repo, check=True, capture_output=True)
            git("init", "-q")
            git("commit", "-q", "--allow-empty", "-m", "base")
            git("branch", "base")
            for f, c in FILES.items():
                with open(os.path.join(repo, f), "w") as fh:
                    fh.write(c)
            git("add", "-A")
            git("commit", "-qm", "deps")
            env = dict(os.environ, PATH=f"{bin_}:/usr/bin:/bin", REVIEW_OFFLINE="1", TMPDIR=t)

            def run(*cmd, **kw):
                p = subprocess.run(cmd, cwd=repo, env=env, capture_output=True, text=True, **kw)
                self.clean(p.stdout, "stdout")
                self.clean(p.stderr, "stderr")
                return p.stdout
            own = run(sys.executable, os.path.join(SCRIPTS, "dep_risk.py"), "--base", "base", input="".join(f + "\n" for f in FILES))
            self.assertIn("from " + HOST, own)
            self.assertEqual(own.count("dependency-confusion"), 5)
            rc = os.path.join(SCRIPTS, "review_checks.sh")
            self.assertIn("from " + HOST, run("bash", rc, "--base", "base"))
            run("bash", rc, "--base", "base", "--full", "--short")
            (ld,) = glob.glob(os.path.join(t, "review-leads.*"))
            for f in ("leads.json", "leads.log"):
                with open(os.path.join(ld, f)) as fh:
                    text = fh.read()
                self.clean(text, f)
                if f == "leads.json":
                    self.assertIn("from " + HOST, text)


if __name__ == "__main__":
    unittest.main()
