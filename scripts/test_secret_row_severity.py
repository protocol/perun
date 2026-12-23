#!/usr/bin/env python3
"""Secret rows (detect-secrets here; gitleaks and trufflehog share the same row() path) carry a deterministic severity: high for a documented
provider token format, low for fixture paths (generic hits only: token evidence beats path), placeholder words, 40/64-hex hashes in hash context and anon-role JWTs, medium otherwise (pure entropy). A credential-named key or URL userinfo password with a random value (length >= 8, Shannon >= 3.0) is high, and a history generic-api-key row is high. Stub detect-secrets, hermetic PATH.
Every token is assembled at runtime, so no literal credential sits in this file. Run: python3 scripts/test_secret_row_severity.py"""
import base64
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

RC = Path(__file__).resolve().parent.parent / ".claude/skills/deep-code-review/scripts/review_checks.sh"
SYS = "bash env git grep sed head tail cat rm mkdir mktemp dirname basename python3 perl timeout gtimeout jq true sort uniq paste tr cut wc awk date cp mv ls find touch tee readlink sleep xargs".split()


def jwt(claims):
    b = lambda o: base64.urlsafe_b64encode(json.dumps(o).encode()).decode().rstrip("=")
    return b({"alg": "HS256"}) + "." + b(claims) + "." + "s" * 20


def tok(seed, n=16):  # a deterministic alphanumeric string built at runtime, so no secret-shaped literal sits in this file
    return re.sub(r"[^A-Za-z0-9]", "", base64.b64encode(hashlib.sha256(seed.encode()).digest()).decode())[:n]


def hx(seed, n=64):
    return hashlib.sha256(seed.encode()).hexdigest()[:n].ljust(n, "a")


GH = "gh" + "p_" + tok("gh", 36)
AK = "AK" + "IA" + tok("ak", 16).upper()
PEM = "-----BEGIN " + "RSA PRIVATE" + " KEY-----"
H64, H40 = hx("h64"), hx("h40", 40)
KEY = "SECRET"
FILES = {
    "live.env": f"T={GH}\n",
    "aws.env": f"K={AK}\n",
    "placeholder.env": "K=" + AK[:4] + "EXAMPLEEXAMPLE12\n",
    "hash.env": "IMG=reg/app@sha" + "256:" + H64 + "\n",
    ".github/wf.yml": "  - uses: o/a@" + H40 + "\n",
    "Cargo.lock": 'checksum = "' + H64 + '"\n',
    "hexkey.env": "JWT_" + KEY + "=" + H64 + "\n",
    "rate.env": "SAMPLE_RATE_" + KEY + "=" + tok("rate") + "\n",
    "ph.env": "API_KEY=your_api_key_here\n",
    "tests/svc.env": "J=" + jwt({"role": "service_role"}) + "\n",
    "tests/generic.env": "P=" + tok("tg") + "\n",
    "anon.env": "J=" + jwt({"role": "anon"}) + "\n",
    "svc.env": "J=" + jwt({"role": "service_role"}) + "\n",
    "generic.env": "P=" + tok("g") + "\n",
    "tests/fixture.env": f"T={GH}\n",
    "shared.env": "SHARED_" + KEY + "=" + H64 + "\n",
    "sums.txt": "sha256=" + H64 + "\n",
    "api.env": "SAMPLE_API_" + KEY + "=" + tok("api", 11) + "\n",
    "db.env": "DB=postgres" + "://u:" + tok("pw", 12) + "@db.example.com/x\n",
    "anonreal.env": "J=" + jwt({"role": "anon"}) + " P=" + tok("ar") + "\n",
    "anonwrite.env": "J=" + jwt({"role": "anon", "scope": "db:write"}) + "\n",
    "authn.env": "J=" + jwt({"role": "authenticated"}) + "\n",
    "long.env": "K=" + "x" * 4100 + " " + GH + "\n",
    "tests/key.pem": PEM + "\n",
    "kw.env": "DB_PASSWORD=" + tok("kw", 20) + "\n",
    "kwph.env": "DB_PASSWORD=changeme-" + tok("kwp", 12) + "\n",
    "kwshort.env": "DB_PASSWORD=" + tok("ks", 6) + "\n",
    "kwflat.env": "AUTH_TOKEN=" + "ab" * 8 + "\n",
    "kwcall.py": "password = get_" + "password()" + "\n",
    "bearer.env": "H=Authorization: Bearer " + tok("br", 24) + "\n",
    "anonpw.env": "J=" + jwt({"role": "anon"}) + " DB_PASSWORD=" + tok("ap", 12) + "\n",
    "phpw.env": "X=your_api_key_here_000 DB_PASSWORD=" + tok("pp", 12) + "\n",
    "anonkey.env": "API_KEY=" + jwt({"role": "anon"}) + "\n",
    "rolelesspw.env": "J=" + jwt({"sub": "u1"}) + " DB_PASSWORD=" + tok("rp", 20) + "\n",
    "tests/kw.env": "DB_PASSWORD=" + tok("tkw", 20) + "\n",
    "ref1.py": 'password = os.environ["' + "DB_PASSWORD" + '"]\n',
    "ref2.js": "const password = process.env.DB_PASSWORD\n",
    "ref3.py": "token = request.headers.authorization\n",
    "ref4.py": "api_key = settings.API_KEY\n",
    "ref5.yml": "secret: ${SECRET_VALUE}\n",
    "qlit.py": 'password = "' + tok("ql", 20) + '"\n',
}
WANT = {"live.env": "high", "aws.env": "high", "placeholder.env": "low", "hash.env": "low", ".github/wf.yml": "low", "Cargo.lock": "low", "hexkey.env": "high", "rate.env": "high", "ph.env": "low", "tests/svc.env": "high", "tests/generic.env": "low", "anon.env": "low", "svc.env": "high", "generic.env": "medium", "tests/fixture.env": "high", "shared.env": "high", "sums.txt": "low",
        "api.env": "high", "db.env": "high", "anonreal.env": "medium", "anonwrite.env": "high", "authn.env": "medium", "long.env": "medium", "tests/key.pem": "high",
        "kw.env": "high", "kwph.env": "low", "kwshort.env": "medium", "kwflat.env": "medium", "kwcall.py": "medium", "bearer.env": "high", "tests/kw.env": "low",
        "anonpw.env": "high", "phpw.env": "high", "anonkey.env": "low", "rolelesspw.env": "high",
        "ref1.py": "medium", "ref2.js": "medium", "ref3.py": "medium", "ref4.py": "medium", "ref5.yml": "medium", "qlit.py": "high"}


def hub(files, gl=None, full=False):
    """Run review_checks.sh on a throwaway repo with stub detect-secrets (rows for every file at line 1) and an optional stub gitleaks
    (gl = (working-tree rows, history rows) as gitleaks JSON lists); returns (rows by (tool, file), raw output)."""
    with tempfile.TemporaryDirectory() as t:
        t = Path(t).resolve()
        for d in ("repo", "bin", "base", "sys", "tmp"):
            (t / d).mkdir()
        for b in SYS:
            p = shutil.which(b)
            if p:
                (t / "sys" / b).symlink_to(p)
        repo = t / "repo"
        g = lambda *a: subprocess.run(["git", "-c", "user.email=t@example.com", "-c", "user.name=t", *a], cwd=repo, check=True, capture_output=True)
        g("init", "-q")
        (repo / "README.md").write_text("x\n")
        g("add", "."); g("commit", "-qm", "base"); g("branch", "base")
        for f, c in files.items():
            (repo / f).parent.mkdir(exist_ok=True)
            (repo / f).write_text(c)
        g("add", "."); g("commit", "-qm", "code")
        res = {"results": {"./" + f: [{"type": "Secret Keyword", "filename": "./" + f, "hashed_secret": "H", "is_verified": False, "line_number": 1}] for f in files}}
        (t / "bin/detect-secrets").write_text('#!/usr/bin/env bash\ncat "$J_ds"\n')
        (t / "ds.json").write_text(json.dumps(res))
        (t / "gl0.json").write_text(json.dumps(gl[0] if gl else []))
        (t / "gl1.json").write_text(json.dumps(gl[1] if gl else []))
        (t / "base/gitleaks").write_text('#!/usr/bin/env bash\nrep=; a=("$@"); w=1; for i in "${!a[@]}"; do [ "${a[$i]}" = -r ] && rep=${a[$((i + 1))]}; [ "${a[$i]}" = --no-git ] && w=0; done\n'
                                         '[ -n "$rep" ] && cat "$J_gl$w.json" >"$rep"\n')
        for n, o in (("semgrep", '{"results":[],"errors":[]}'), ("trivy", '{"Results":[]}')):
            (t / "base" / n).write_text(f"#!/bin/sh\necho '{o}'\n")
        for p in ("bin/detect-secrets", "base/semgrep", "base/trivy", "base/gitleaks"):
            (t / p).chmod(0o755)
        env = {"PATH": f"{t}/bin:{t}/base:{t}/sys", "HOME": os.environ["HOME"], "J_ds": str(t / "ds.json"), "J_gl": str(t / "gl"), "REAL_HOME": os.environ["HOME"],
               "PERUN_HEAVY_DIR": str(t / "heavy"), "DCR_CACHE_ROOT": str(t / "nocache"), "DCR_USER_BIN": "", "TMPDIR": str(t / "tmp")}
        r = subprocess.run(["bash", str(RC), *(["--full"] if full else ["--base", "base"])], cwd=repo, capture_output=True, text=True, env=env)
        rows = {(x["tool"], x["file"].removeprefix("./")): x for x in json.loads(r.stdout)}
        return rows, r.stdout + r.stderr, json.loads(r.stdout)


def glrow(rule, f, n):
    return {"RuleID": rule, "Description": "d", "File": f, "StartLine": n, "Fingerprint": f"fp{f}{n}", "Secret": "x", "Match": "x"}


class Sev(unittest.TestCase):
    def test_severity(self):
        rows, out, _ = hub(FILES)
        got = {f: rows[("detect-secrets", f)].get("severity") for f in WANT if ("detect-secrets", f) in rows}
        self.assertEqual(got, WANT, out[-400:])
        for f in WANT:
            self.assertNotIn("[severity", rows[("detect-secrets", f)]["text"])  # a structured field only: no suffix for trailing-tag parsers
        for v in (GH, AK, tok("g"), tok("rate"), tok("api", 11), tok("pw", 12), tok("kw", 20), H64):
            self.assertNotIn(v, out)

    def test_presigned_and_history(self):
        pre = "u=https://h.example.com/x?X-Amz-Credential=" + AK + "/20250101/us-east-1/s3/aws4_request\n"
        rows, out, _ = hub({"src/presign.py": "import os\n" + pre, "src/presign2.py": "import os\n" + pre.rstrip("\n") + " t=" + GH + "\n"}, full=True,
                           gl=([glrow("aws-access-token", "src/presign.py", 2), glrow("aws-access-token", "src/presign2.py", 2)],
                               [glrow("aws-access-token", "gone/a.txt", 5), glrow("generic-api-key", "gone/b.txt", 5)]))
        p = rows[("gitleaks", "src/presign.py")]
        self.assertEqual((p.get("hint"), p.get("severity")), ("non-secret-lead", "low"), out[-400:])
        self.assertEqual(rows[("gitleaks", "src/presign2.py")]["severity"], "high")  # a real token beside a presigned key id
        self.assertEqual(rows[("gitleaks-history", "gone/a.txt")]["severity"], "high")
        self.assertEqual(rows[("gitleaks-history", "gone/b.txt")]["severity"], "high")  # generic-api-key with no readable line

    def test_collapse_keeps_high(self):
        files = {f"tests/f{i}.txt": "P=" + tok(f"c{i}") + "\n" for i in range(5)}
        files["tests/hi.txt"] = "P=" + GH + "\n"
        files.update({"cfg.env": "".join("P=" + tok(f"d{i}") + "\n" for i in range(4)) + "P=" + GH + "\n"})
        gl = [glrow("generic-api-key", f, 1) for f in files if f != "cfg.env"] + [glrow("generic-api-key", "cfg.env", i) for i in range(1, 6)]
        _, out, lst = hub(files, full=True, gl=(gl, []))
        g = [r for r in lst if r["tool"] == "gitleaks"]
        hi = {r["file"].removeprefix("./") + ":" + str(r["line"]) for r in g if r.get("severity") == "high"}
        self.assertEqual(hi, {"tests/hi.txt:1", "cfg.env:5"}, out[-300:])
        summ = {r["rule"]: r["severity"] for r in g if r["rule"].endswith("summary")}
        self.assertEqual(summ, {"likely-fixture-summary": "low", "generic-api-key-summary": "medium"})


if __name__ == "__main__":
    unittest.main()
