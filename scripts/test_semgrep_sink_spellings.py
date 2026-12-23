#!/usr/bin/env python3
"""Tests for further spellings of sinks and inputs in templates/semgrep-taint/{js,py}.yml: a shell through an inline require or
`sh -c`, file writes and deletes, fs/promises, pathlib joins, os.remove, requests and httpx client objects, undici, Hono and tRPC
inputs, and a where-filter that is the request object. Each spelling has a vulnerable line, marked `ruleid: <rule>` on the line
before, and a safe twin that must stay free of that rule. RULES=<dir> checks another copy of the rules. The live check needs
semgrep: it prints SKIP and exits 0 without it, unless REQUIRE_SEMGREP=1, which fails instead. All names are fictional. Plain
asserts."""
# semgrep-live-test
import json, os, re, shutil, subprocess, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RULES = os.environ.get("RULES") or os.path.join(ROOT, ".claude", "skills", "deep-code-review", "templates", "semgrep-taint")

SHELL = '''const cp = require("child_process");
const { spawn, execFile } = require("child_process");

app.get("/a", (req, res) => {
  // ruleid: command-injection
  require("child_process").exec("ping " + req.query.h);
  // ruleid: command-injection
  require("node:child_process").execSync("ping " + req.query.h);
  // ruleid: command-injection
  spawn("sh", ["-c", "ping " + req.query.h]);
  // ruleid: command-injection
  cp.spawnSync("/bin/bash", ["-c", req.query.h]);
});

app.get("/safe", (req, res) => {
  require("child_process").exec("uptime");
  execFile("ping", ["--", req.query.h]);
  spawn("sh", ["-c", "uptime"]);
  spawn("ping", ["-c", req.query.count]);
});
'''

FILESYSTEM = '''const fs = require("fs");
const path = require("path");
const { readFile, unlink } = require("fs/promises");

app.post("/a", async (req, res) => {
  // ruleid: path-traversal
  await fs.promises.writeFile(path.join(base, req.body.name), req.body.data);
  // ruleid: path-traversal
  fs.unlinkSync(base + req.query.f);
  // ruleid: path-traversal
  fs.createWriteStream(req.query.f);
  // ruleid: path-traversal
  await readFile(path.join(base, req.query.f));
  // ruleid: path-traversal
  await unlink(req.query.f);
  // ruleid: path-traversal
  await fs.promises.rm(req.body.dir, { recursive: true });
});

app.post("/safe", async (req, res) => {
  await fs.promises.writeFile(path.join(base, path.basename(req.body.name)), req.body.data);
  fs.unlinkSync(base + "cache");
  await readFile(path.join(base, "index.html"));
  await fs.promises.writeFile(path.join(base, "note"), req.body.data);
});
'''

FETCH = '''const { request } = require("undici");

app.get("/a", async (req, res) => {
  // ruleid: ssrf
  await request(req.query.url);
});

app.get("/safe", async (req, res) => {
  await request("https://api.example.com/v1", { headers: { q: req.query.q } });
});
'''

WORKER = '''app.get("/a", async (c) => {
  // ruleid: ssrf
  await fetch(c.req.query("u"));
  // ruleid: path-traversal
  fs.readFileSync(c.req.param("f"));
  const body = await c.req.json();
  // ruleid: ssrf
  await fetch(body.url);
});

app.get("/safe", async (c) => {
  await fetch(c.env.API_URL);
});

export const router = t.router({
  load: publicProcedure.input(schema).mutation(async ({ input }) => {
    // ruleid: ssrf
    await fetch(input.url);
  }),
  read: publicProcedure.input(schema).query(async ({ ctx, input }) =>
    // ruleid: path-traversal
    fs.readFileSync(input.name)),
  safe: publicProcedure.input(schema).query(async ({ ctx, input }) => {
    await fetch(ctx.config.url);
  }),
});

export function plain({ input }) {
  return fetch(input.url);
}
'''

WHERE = '''app.get("/a", async (req, res) => {
  // ruleid: orm-where-from-request
  res.json(await User.findAll({ where: req.query }));
  // ruleid: orm-where-from-request
  res.json(await prisma.user.findMany({ where: req.body, take: 10 }));
});

app.get("/safe", async (req, res) => {
  res.json(await User.findAll({ where: { id: req.query.id } }));
  res.json(await prisma.user.findMany({ where: filter }));
});
'''

PATHS = '''from pathlib import Path
import os
from flask import Flask, request

app = Flask(__name__)


@app.route("/a")
def a():
    # ruleid: path-traversal
    text = (Path("/srv") / request.args["f"]).read_text()
    # ruleid: path-traversal
    (BASE / request.args["f"]).write_bytes(b"x")
    # ruleid: path-traversal
    os.remove("/srv/" + request.args["f"])
    # ruleid: path-traversal
    os.unlink("/srv/" + request.args["f"])
    return text


@app.route("/safe")
def safe():
    (Path("/srv") / os.path.basename(request.args["f"])).read_text()
    os.remove("/srv/cache")
    return "ok"
'''

CLIENTS = '''import requests
import httpx
from flask import Flask, request

app = Flask(__name__)


@app.route("/a")
def a():
    u = request.args["u"]
    # ruleid: ssrf
    requests.Session().post(request.json["u"])
    s = requests.Session()
    # ruleid: ssrf
    s.get(u)
    with httpx.Client() as c:
        # ruleid: ssrf
        c.get(u)
    # ruleid: ssrf
    httpx.Client().request("GET", u)
    # ruleid: ssrf
    self_http_client.post(u)
    return "ok"


@app.route("/safe")
def safe():
    key = request.args["k"]
    requests.Session().post("https://api.example.com", json={"k": key})
    redis_client.get(key)
    session.get(key)
    with httpx.Client() as c:
        c.get("https://api.example.com", params={"k": key})
    return "ok"
'''

FILES = {"shell.js": SHELL, "files.js": FILESYSTEM, "fetch.js": FETCH, "worker.ts": WORKER, "where.js": WHERE, "paths.py": PATHS,
         "clients.py": CLIENTS}
RULE_IDS = ("command-injection", "path-traversal", "ssrf", "orm-where-from-request")
WANT = set()
for name, body in FILES.items():
    for i, line in enumerate(body.splitlines()):
        m = re.fullmatch(r"(?://|#) ruleid: ([\w-]+)", line.strip())
        if m:
            WANT.add((name, m.group(1), i + 2))
assert len(WANT) == 27, len(WANT)

if shutil.which("semgrep"):
    with tempfile.TemporaryDirectory() as d:
        for n, b in FILES.items():
            open(os.path.join(d, n), "w").write(b)
        env = dict(os.environ, HOME=d, SEMGREP_USER_HOME=d)
        run = subprocess.run(["semgrep", "--config", os.path.join(RULES, "js.yml"), "--config", os.path.join(RULES, "py.yml"), "--metrics=off",
                              "--disable-version-check", "--json", "--quiet", "--"] + list(FILES), capture_output=True, text=True, env=env, cwd=d)
        r = json.loads(run.stdout)
    assert not r["errors"], r["errors"]
    got = {(x["path"], x["check_id"].rsplit(".", 1)[-1], x["start"]["line"]) for x in r["results"]}
    got = {g for g in got if g[1] in RULE_IDS}
    assert got == WANT, ("missing", sorted(WANT - got), "extra", sorted(got - WANT))
    print("semgrep-sink-spellings: live ok")
elif os.environ.get("REQUIRE_SEMGREP") == "1":
    sys.exit("FAIL: semgrep not installed but REQUIRE_SEMGREP=1, so the live check cannot be skipped")
else:
    print("SKIP: semgrep not installed (offline pins only)")
print("semgrep-sink-spellings: ok")
