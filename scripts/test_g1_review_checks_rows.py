#!/usr/bin/env python3
"""review_checks.sh --full rows for the G1 API pilot: tool `ownership` (ownership_sibling_check.py) and tool `privileged-route` (route_auth_map.py --privileged).

Each tool gets a fixture where its row appears and a clean fixture with no row. Fictional names only.
"""
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

RC = Path(__file__).resolve().parent.parent / ".claude/skills/deep-code-review/scripts/review_checks.sh"
ENV = dict(os.environ, PATH="/usr/bin:/bin")

OWN_BAD = """const express = require('express');
const app = express();
app.get('/notes/:id', requireAuth, async (req, res) => {
  const n = await Note.findOne({ _id: req.params.id, owner: req.user.id });
  res.json(n);
});
app.get('/notes/:id/raw', requireAuth, async (req, res) => {
  const n = await Note.findOne({ _id: req.params.id });
  res.json(n);
});
"""
OWN_OK = OWN_BAD.replace("findOne({ _id: req.params.id });", "findOne({ _id: req.params.id, owner: req.user.id });")
PRIV_BAD = """const express = require('express');
const app = express();
app.delete('/admin/users/:id', requireAuth, async (req, res) => {
  await User.deleteOne({ _id: req.params.id });
  res.sendStatus(204);
});
"""
PRIV_OK = PRIV_BAD.replace("requireAuth", "requireAuth, requireAdmin")


def run(t, name, src):
    g = Path(t) / name
    g.mkdir()
    (g / "api.js").write_text(src)
    for a in (["init", "-q"], ["add", "api.js"], ["-c", "user.email=a@example.com", "-c", "user.name=Acme", "commit", "-qm", "fixture"]):
        subprocess.run(["git", "-C", str(g), *a], check=True, capture_output=True, env=ENV)
    r = subprocess.run(["bash", str(RC), "--full", "--repo", str(g)], capture_output=True, text=True, env=ENV)
    return json.loads(r.stdout)


class Rows(unittest.TestCase):
    def test_rows(self):
        with tempfile.TemporaryDirectory() as t:
            rows = lambda n, s, tool: [x for x in run(t, n, s) if x["tool"] == tool]
            o = rows("o1", OWN_BAD, "ownership")
            self.assertEqual([(x["file"], x["line"], x["rule"]) for x in o], [("api.js", 8, "ownership-sibling")])
            self.assertEqual(rows("o2", OWN_OK, "ownership"), [])
            p = rows("p1", PRIV_BAD, "privileged-route")
            self.assertEqual([(x["file"], x["line"], x["rule"]) for x in p], [("api.js", 3, "privileged-route")])
            self.assertEqual(rows("p2", PRIV_OK, "privileged-route"), [])

    def test_empty_repo_full_scans_clean(self):
        """An unborn HEAD (empty repo, no commits) must not die with git's ambiguous-argument error (exit 128)."""
        with tempfile.TemporaryDirectory() as t:
            subprocess.run(["git", "init", "-q", t], check=True)
            r = subprocess.run(["bash", str(RC), "--repo", t, "--full"], capture_output=True, text=True, env=ENV)
            self.assertEqual(r.returncode, 0, r.stderr[-300:])
            self.assertNotIn("ambiguous argument", r.stderr)
            self.assertIsInstance(json.loads(r.stdout), list)
            r = subprocess.run(["bash", str(RC), "--repo", t, "--full", "--history"], capture_output=True, text=True, env=ENV)
            self.assertEqual(r.returncode, 0, r.stderr[-300:])
            self.assertNotIn("ambiguous argument", r.stderr)
            self.assertIsInstance(json.loads(r.stdout), list)

    def test_offline_makes_no_network_call(self):
        """REVIEW_OFFLINE=1: shimmed network tools are never invoked and each online check is a not-checked row."""
        with tempfile.TemporaryDirectory() as t:
            shims, g, hit = Path(t) / "shims", Path(t) / "repo", Path(t) / "hit"
            shims.mkdir(), g.mkdir()
            for n in ("npm", "pnpm", "pip-audit", "govulncheck", "osv-scanner", "curl", "wget", "guarddog"):
                (shims / n).write_text(f'#!/bin/sh\necho {n} >> "{hit}"\nexit 99\n')
                (shims / n).chmod(0o755)
            (shims / "go").write_text("#!/bin/sh\nexit 1\n")  # local go vet only: must not log, must not need the network
            (shims / "go").chmod(0o755)
            (g / "package-lock.json").write_text('{"lockfileVersion":3,"packages":{}}')
            (g / "package.json").write_text('{"name":"demo","version":"1.0.0"}')
            (g / "go.mod").write_text("module example.com/demo\n\ngo 1.21\n")
            (g / "main.go").write_text("package main\n\nfunc main() {}\n")
            (g / "Dockerfile").write_text("FROM node:18\n")
            env = dict(ENV, PATH=f"{shims}:/usr/bin:/bin", REVIEW_OFFLINE="1", REVIEW_OSV="1", REVIEW_EXPLOIT_RANK="1", REVIEW_SCORECARD="1", DCR_CACHE_ROOT=str(Path(t) / "cache"))
            for a in (["init", "-q"], ["add", "."], ["-c", "user.email=a@example.com", "-c", "user.name=Acme", "commit", "-qm", "fixture"]):
                subprocess.run(["git", "-C", str(g), *a], check=True, capture_output=True, env=env)
            r = subprocess.run(["bash", str(RC), "--repo", str(g), "--full"], capture_output=True, text=True, env=env)
            self.assertEqual(r.returncode, 0, r.stderr[-300:])
            self.assertFalse(hit.exists(), hit.read_text() if hit.exists() else "")
            nc = {x["tool"] for x in json.loads(r.stdout) if x["rule"] == "not-checked" and "offline" in x["message"]}
            self.assertIn("dep-currency", nc)
            self.assertIn("dep-scan", nc)
            self.assertIn("govulncheck", nc)
            self.assertIn("REVIEW_EXPLOIT_RANK=1 ignored", r.stderr)

    def test_hub_kics_and_scorecard_get_no_route_out(self):
        """kics (latest-release lookup) and scorecard --local (image registry) have no switch, so the hub hands them a dead proxy."""
        with tempfile.TemporaryDirectory() as t:
            shims, g, seen = Path(t) / "shims", Path(t) / "repo", Path(t) / "seen"
            shims.mkdir(), g.mkdir()
            for n in ("kics", "scorecard"):
                (shims / n).write_text(f'#!/bin/sh\necho "{n} $HTTPS_PROXY $https_proxy $HTTP_PROXY $http_proxy [$NO_PROXY$no_proxy]" >> "{seen}"\nexit 1\n')
                (shims / n).chmod(0o755)
            (g / "Dockerfile").write_text("FROM node:18\n")
            (g / ".github/workflows").mkdir(parents=True)
            (g / ".github/workflows/ci.yml").write_text("on: push\n")
            env = dict(ENV, PATH=f"{shims}:/usr/bin:/bin", NO_PROXY="api.github.com", no_proxy="index.docker.io", **dict.fromkeys(("HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy"), "http://proxy.example:3128"), REVIEW_OFFLINE="1", DCR_CACHE_ROOT=str(Path(t) / "cache"))
            for a in (["init", "-q"], ["add", "."], ["-c", "user.email=a@example.com", "-c", "user.name=Acme", "commit", "-qm", "fixture"]):
                subprocess.run(["git", "-C", str(g), *a], check=True, capture_output=True, env=env)
            r = subprocess.run(["bash", str(RC), "--repo", str(g), "--full"], capture_output=True, text=True, env=env)
            self.assertEqual(r.returncode, 0, r.stderr[-300:])
            dead = " ".join(["http://127.0.0.1:0"] * 4)
            self.assertEqual(sorted(seen.read_text().splitlines()), [f"kics {dead} []", f"scorecard {dead} []"])


if __name__ == "__main__":
    unittest.main()
