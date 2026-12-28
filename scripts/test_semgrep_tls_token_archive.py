#!/usr/bin/env python3
"""Tests for further forms of switched-off TLS checks (JS assignment and checkServerIdentity, Go InsecureSkipVerify, `curl -k` and
`wget --no-check-certificate` in shell scripts and Dockerfiles), and for two INFO leads: a token verified against a remote or
shared issuer with no audience, and an archive entry name joined into a path with no containment check. Semgrep samples mark a
vulnerable line `ruleid: <rule>` on the line before; every other line must stay free of these rules. RULES=<dir> checks another
copy of the rules, SCRIPTS=<dir> another copy of insecure_defaults.py. The live check needs semgrep: it prints SKIP and exits 0
without it, unless REQUIRE_SEMGREP=1, which fails instead. All names are fictional. Plain asserts."""
# semgrep-live-test
import json, os, re, shutil, subprocess, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKILL = os.path.join(ROOT, ".claude", "skills", "deep-code-review")
RULES = os.environ.get("RULES") or os.path.join(SKILL, "templates", "semgrep-taint")
SCRIPTS = os.environ.get("SCRIPTS") or os.path.join(SKILL, "scripts")

# insecure_defaults.py: the lines of each file that must be reported as tls-verify-off; all other lines must not.
SHELL = {
    "deploy.sh": ("""#!/bin/sh
curl -k https://api.example.com/a
curl -fsSLk https://api.example.com/b
wget --no-check-certificate https://api.example.com/c
curl --insecure "$URL"
curl -K config.txt https://api.example.com/d
curl -fsS https://api.example.com/e
# curl -k https://api.example.com/f
curl -k https://localhost:8443/health
tar -xzk -f a.tgz && curl -sS https://api.example.com/g
echo done  # never use curl -k
curl -dkey=value https://api.example.com/h
curl -Lokubectl https://api.example.com/i
curl -sk4 https://api.example.com/j
""", {2, 3, 4, 5, 14}),
    "Dockerfile": ("""FROM alpine
RUN curl -sk https://api.example.com/tool -o /usr/bin/tool
RUN curl -sS https://api.example.com/tool | sort -k 2
""", {2}),
    "client.ts": ("""const agent = new https.Agent();
agent.options.rejectUnauthorized = false;
const b = new https.Agent({ checkServerIdentity: () => undefined });
const c = new https.Agent({ checkServerIdentity: verifyPin });
""", {2, 3}),
    "client.go": ("""package client

func f(c *tls.Config) {
	c.InsecureSkipVerify = true
	c.MinVersion = tls.VersionTLS12
}
""", {4}),
}

AGENT = '''const https = require("https");
const options = {};
// ruleid: tls-verify-off
options.rejectUnauthorized = false;
// ruleid: tls-verify-off
new https.Agent({ checkServerIdentity: () => undefined });
// ruleid: tls-verify-off
new https.Agent({ checkServerIdentity: (host, cert) => {} });
options.rejectUnauthorized = true;
new https.Agent({ checkServerIdentity: (host, cert) => verifyPin(host, cert) });
new https.Agent({ checkServerIdentity: (host, cert) => { if (cert.subject.CN !== host) return new Error("host"); } });
new https.Agent({ rejectUnauthorized: process.env.NODE_ENV === "production" });
'''

CLIENT = '''package client

import "crypto/tls"

func insecure(c *tls.Config) {
	// ruleid: tls-verify-off
	_ = &tls.Config{InsecureSkipVerify: true}
	// ruleid: tls-verify-off
	c.InsecureSkipVerify = true
	_ = &tls.Config{InsecureSkipVerify: false}
}
'''

TOKENS = '''import { createRemoteJWKSet, jwtVerify } from "jose";
import jwt from "jsonwebtoken";

const keys = createRemoteJWKSet(new URL("https://id.example.com/keys"));

export async function open(token) {
  // ruleid: perun.js.jwt-no-audience
  await jwtVerify(token, keys);
  // ruleid: jwt-no-audience
  await jwtVerify(token, keys, { issuer: "https://id.example.com" });
  // ruleid: jwt-no-audience
  await google.verifyIdToken({ idToken: token });
}

export async function closed(token) {
  await jwtVerify(token, keys, { issuer: "https://id.example.com", audience: "api" });
  await google.verifyIdToken({ idToken: token, audience: CLIENT_ID });
  await jwtVerify(token, localSecret);
  jwt.verify(token, process.env.SECRET);
}
'''

GOOGLE = '''from google.oauth2 import id_token


def open_(token, request):
    # ruleid: perun.py.jwt-no-audience
    return id_token.verify_oauth2_token(token, request)


def closed(token, request):
    id_token.verify_oauth2_token(token, request, CLIENT_ID)
    return id_token.verify_oauth2_token(token, request, audience=CLIENT_ID)
'''

UNZIP = '''const AdmZip = require("adm-zip");

function unpack(archive, dir) {
  for (const entry of new AdmZip(archive).getEntries()) {
    // ruleid: archive-entry-path
    fs.writeFileSync(path.join(dir, entry.entryName), entry.getData());
  }
}

function confined(archive, dir) {
  for (const entry of new AdmZip(archive).getEntries()) {
    const target = path.resolve(dir, entry.entryName);
    if (!target.startsWith(dir + path.sep)) continue;
    fs.writeFileSync(target, entry.getData());
  }
}

function noDots(entry, dir) {
  if (entry.entryName.includes("..")) return null;
  return path.join(dir, entry.entryName);
}

function relative(entry, dir) {
  const target = path.join(dir, entry.entryName);
  if (path.relative(dir, target).slice(0, 2) === "..") return null;
  return target;
}

function inside(entry, dir) {
  const target = path.join(dir, entry.entryName);
  return isPathInside(target, dir) ? target : null;
}

function subPath(entry, dir) {
  const target = path.join(dir, entry.entryName);
  return isSubPath(dir, target) ? target : null;
}

function flat(entry, dir) {
  return path.join(dir, path.basename(entry.entryName));
}
'''

UNTAR = '''import os
import tarfile


def unpack(src, dest):
    with tarfile.open(src) as tar:
        # ruleid: archive-entry-path
        tar.extractall(dest)
    # ruleid: archive-entry-path
    tarfile.open(src).extractall(dest)
    t = tarfile.open(src)
    for member in t.getmembers():
        # ruleid: archive-entry-path
        write(os.path.join(dest, member.name))


def filtered(src, dest):
    with tarfile.open(src) as tar:
        tar.extractall(dest, filter="data")
    zipfile.ZipFile(src).extractall(dest)
    tarfile.open(src).extractall(dest, members=safe_members(src))


def guarded(src, dest):
    t = tarfile.open(src)
    for member in t.getmembers():
        target = os.path.join(dest, member.name)
        if not Path(target).resolve().is_relative_to(dest):
            raise ValueError(target)
        write(target)


def checked_first(src, dest):
    with tarfile.open(src) as tar:
        for member in tar.getmembers():
            if os.path.commonpath([dest, os.path.realpath(os.path.join(dest, member.name))]) != dest:
                raise ValueError(member.name)
        tar.extractall(dest)


def confined(src, dest):
    t = tarfile.open(src)
    for member in t.getmembers():
        target = os.path.join(dest, member.name)
        if os.path.commonpath([dest, os.path.realpath(target)]) == dest:
            write(target)


for member in tarfile.open(SRC).getmembers():
    if os.path.commonpath([DEST, os.path.join(DEST, member.name)]) == DEST:
        write(os.path.join(DEST, member.name))

for member in tarfile.open(SRC).getmembers():
    target = os.path.join(DEST, member.name)
    if Path(target).resolve().is_relative_to(DEST):
        write(target)
'''

GOZIP = '''package archive

import (
	"archive/tar"
	"archive/zip"
	"path/filepath"
	"strings"
)

func unzip(z *zip.Reader, dir string) {
	for _, f := range z.File {
		// ruleid: archive-entry-path
		write(filepath.Join(dir, f.Name))
	}
}

func untar(tr *tar.Reader, dir string) {
	hdr, err := tr.Next()
	_ = err
	// ruleid: archive-entry-path
	write(filepath.Join(dir, hdr.Name))
}

func confined(z *zip.Reader, dir string) {
	for _, f := range z.File {
		p := filepath.Join(dir, f.Name)
		if !strings.HasPrefix(p, dir) {
			continue
		}
		write(p)
	}
}

func unzipLocal(z *zip.Reader, dir string) {
	for _, f := range z.File {
		if !filepath.IsLocal(f.Name) {
			continue
		}
		write(filepath.Join(dir, f.Name))
	}
}

func untarPrefix(tr *tar.Reader, dir string) error {
	for {
		hdr, err := tr.Next()
		if err != nil {
			return err
		}
		target := filepath.Join(dir, hdr.Name)
		if !strings.HasPrefix(target, filepath.Clean(dir)+string(os.PathSeparator)) {
			return errEscape
		}
		write(target)
	}
}

func untarLocal(tr *tar.Reader, dir string) error {
	for {
		hdr, err := tr.Next()
		if err != nil {
			return err
		}
		if !filepath.IsLocal(hdr.Name) {
			return errEscape
		}
		write(filepath.Join(dir, hdr.Name))
	}
}

func plain(u User, dir string) {
	write(filepath.Join(dir, u.Name))
}
'''

FILES = {"agent.js": AGENT, "client.go": CLIENT, "tokens.js": TOKENS, "google_token.py": GOOGLE, "unzip.js": UNZIP, "untar.py": UNTAR,
         "archive.go": GOZIP}
RULE_IDS = ("tls-verify-off", "jwt-no-audience", "archive-entry-path")
WANT = set()
for name, body in FILES.items():
    for i, line in enumerate(body.splitlines()):
        m = re.fullmatch(r"(?://|#) ruleid: (?:perun\.(?:js|py)\.)?([\w-]+)", line.strip())
        if m:
            WANT.add((name, m.group(1), i + 2))
assert len(WANT) == 15, len(WANT)

with tempfile.TemporaryDirectory() as d:
    for n, (body, _) in SHELL.items():
        open(os.path.join(d, n), "w").write(body)
    out = subprocess.run([sys.executable, "-I", os.path.join(SCRIPTS, "insecure_defaults.py"), d], capture_output=True, text=True, check=True).stdout
    rows = {(r.split("\t")[0], int(r.split("\t")[1])) for r in out.splitlines() if r.split("\t")[2] == "tls-verify-off"}
    want = {(n, line) for n, (_, lines) in SHELL.items() for line in lines}
    assert rows == want, ("missing", sorted(want - rows), "extra", sorted(rows - want))

if shutil.which("semgrep"):
    with tempfile.TemporaryDirectory() as d:
        for n, b in FILES.items():
            open(os.path.join(d, n), "w").write(b)
        env = dict(os.environ, HOME=d, SEMGREP_USER_HOME=d)
        args = [a for y in ("js.yml", "py.yml", "go.yml") for a in ("--config", os.path.join(RULES, y))]
        run = subprocess.run(["semgrep"] + args + ["--metrics=off", "--disable-version-check", "--json", "--quiet", "--"] + list(FILES),
                             capture_output=True, text=True, env=env, cwd=d)
        r = json.loads(run.stdout)
    assert not r["errors"], r["errors"]
    got = {(x["path"], x["check_id"].rsplit(".", 1)[-1], x["start"]["line"]) for x in r["results"]}
    got = {g for g in got if g[1] in RULE_IDS}
    assert got == WANT, ("missing", sorted(WANT - got), "extra", sorted(got - WANT))
    print("semgrep-tls-token-archive: live ok")
elif os.environ.get("REQUIRE_SEMGREP") == "1":
    sys.exit("FAIL: semgrep not installed but REQUIRE_SEMGREP=1, so the live check cannot be skipped")
else:
    print("SKIP: semgrep not installed (shell checks only)")
print("semgrep-tls-token-archive: ok")
