#!/usr/bin/env python3
"""Tests for perun.js.missing-await-check (templates/semgrep-taint/js.yml). A call to an async function used as a condition
without `await` is always truthy, so a permission check passes for everyone. The rule needs the async declaration in the same file;
an imported check is not reported, because a name does not tell whether it is async. Fixtures carry `// ruleid:` on the line before
each required row; every other line must stay free of the rule. RULES=<dir> checks another copy of the rules. The live check needs
semgrep: it prints SKIP and exits 0 without it, unless REQUIRE_SEMGREP=1, which fails instead. All names are fictional. Plain
asserts."""
# semgrep-live-test
import json, os, re, shutil, subprocess, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RULES = os.environ.get("RULES") or os.path.join(ROOT, ".claude", "skills", "deep-code-review", "templates", "semgrep-taint")
CONFIG = os.path.join(RULES, "js.yml")
ID = "missing-await-check"

SAME = '''export async function isAdmin(req) {
  return (await load(req)).role === "admin";
}

export function handler(req, res, other) {
  // ruleid: missing-await-check
  if (isAdmin(req)) return res.send("a");
  // ruleid: missing-await-check
  if (!canEdit(req)) return res.sendStatus(403);
  // ruleid: missing-await-check
  if (req.user && isOwner(req)) return res.send("b");
  // ruleid: missing-await-check
  if (isOwner(req) || req.user) return res.send("c");
  // ruleid: missing-await-check
  const label = isAdmin(req) ? "yes" : "no";
  // ruleid: missing-await-check
  const both = isAdmin(req) && other;
  return { label, both };
}

export async function safe(req, res, cache) {
  if (await isAdmin(req)) return res.send("a");
  if (!(await canEdit(req))) return res.sendStatus(403);
  if (req.user && (await isOwner(req))) return res.send("b");
  isAdmin(req).then(log);
  const pending = cache.hit || isAdmin(req);
  const [a, b] = await Promise.all([isAdmin(req), canEdit(req)]);
  if (a && b) return isOwner(req);
  if (isLocal(req)) return res.send("d");
}

function isLocal(req) {
  return req.ip === "127.0.0.1";
}

const canEdit = async (req) => Boolean(req.user);

async function isOwner(req) {
  return Boolean(req.user);
}

export class Docs {
  async owns(id) {
    return Boolean(id);
  }
  async read(id) {
    // ruleid: missing-await-check
    if (!this.owns(id)) throw new Error("no");
    if (!(await this.owns(id))) throw new Error("no");
    return id;
  }
}
'''

# synchronous helpers, declared and imported, and a sync arrow before and after the call: none of these may report
SYNC = '''import { canDelete, hasPermission } from "./perms";

const isLocal = (req) => req.ip === "127.0.0.1";

export const handler = async (req, res) => {
  if (!canDelete(req.user)) return res.sendStatus(403);
  if (hasPermission(req.user, "x")) return res.send("a");
  if (isLocal(req)) return res.send("b");
  if (!isFresh(req)) return res.send("c");
};

const isFresh = (req) => {
  return req.fresh;
};

const queue = async.queue(worker);
const wrapped = asyncHandler(load);
export function push(job) {
  if (queue(job)) return "d";
  if (wrapped(job)) return "e";
}
'''

# the async arrow declared before the call
ARROW = '''export const canRead = async (user) => Boolean(user);

export function view(user) {
  // ruleid: missing-await-check
  if (!canRead(user)) return null;
  return user;
}
'''

FILES = {"same.ts": SAME, "sync.ts": SYNC, "arrow.ts": ARROW}
WANT = {(n, i + 2) for n, b in FILES.items() for i, line in enumerate(b.splitlines()) if line.strip() == "// ruleid: " + ID}
assert len(WANT) == 8, sorted(WANT)

text = open(CONFIG).read()
m = re.search(rf"^- id: perun\.js\.{ID}\n(.*?)(?=^- id: |\Z)", text, re.S | re.M)
assert m and 'cwe: "CWE-863"' in m.group(1) and "severity: WARNING" in m.group(1), "severity or CWE"

if shutil.which("semgrep"):
    with tempfile.TemporaryDirectory() as d:
        for n, b in FILES.items():
            open(os.path.join(d, n), "w").write(b)
        env = dict(os.environ, HOME=d, SEMGREP_USER_HOME=d)
        run = subprocess.run(["semgrep", "--config", CONFIG, "--metrics=off", "--disable-version-check", "--json", "--quiet", "--"] + list(FILES),
                             capture_output=True, text=True, env=env, cwd=d)
        r = json.loads(run.stdout)
    assert not r["errors"], r["errors"]
    got = {(x["path"], x["start"]["line"]) for x in r["results"] if x["check_id"].endswith(ID)}
    assert got == WANT, ("missing", sorted(WANT - got), "extra", sorted(got - WANT))
    print("semgrep-missing-await: live ok")
elif os.environ.get("REQUIRE_SEMGREP") == "1":
    sys.exit("FAIL: semgrep not installed but REQUIRE_SEMGREP=1, so the live check cannot be skipped")
else:
    print("SKIP: semgrep not installed (offline pins only)")
print("semgrep-missing-await: ok")
