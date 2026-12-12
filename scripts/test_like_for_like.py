#!/usr/bin/env python3
"""Tests for like_for_like.py: exit 0 same, 1 differ, 2 bad input."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / ".claude/skills/agentic-delivery/scripts/like_for_like.py"
BASE = {"credential_class": "read token", "env": "prod", "route": "/health", "method": "GET", "headers": ["Authorization"]}


class T(unittest.TestCase):
    def run_pair(self, a, b, raw=False):
        with tempfile.TemporaryDirectory() as d:
            paths = []
            for i, rec in enumerate((a, b)):
                p = Path(d) / f"{i}.json"
                p.write_text(rec if raw else json.dumps(rec))
                paths.append(str(p))
            return subprocess.run([sys.executable, str(SCRIPT), *paths], capture_output=True, text=True)

    def test_same(self):
        r = self.run_pair(BASE, dict(BASE, headers=["authorization", "AUTHORIZATION"]))
        self.assertEqual((r.returncode, r.stdout.strip()), (0, "like for like"))

    def test_credential_class_differs(self):
        r = self.run_pair(BASE, dict(BASE, credential_class="anonymous", headers=[]))
        self.assertEqual(r.returncode, 1)
        self.assertIn("differs: credential_class: read token != anonymous", r.stdout)
        self.assertIn("differs: headers:", r.stdout)
        self.assertNotIn("route", r.stdout)

    def test_case_normalised(self):
        self.assertEqual(self.run_pair(BASE, dict(BASE, method="get", credential_class="Read Token", env="PROD")).returncode, 0)

    def test_each_field_alone(self):
        for k, v in (("credential_class", "anonymous"), ("env", "staging"), ("route", "/health/"),
                     ("method", "POST"), ("headers", ["Authorization", "X-Extra"])):
            r = self.run_pair(BASE, dict(BASE, **{k: v}))
            self.assertEqual(r.returncode, 1, k)
            self.assertEqual([l.split(":")[1].strip() for l in r.stdout.splitlines()], [k], k)

    def test_headers_optional(self):
        a = {k: v for k, v in BASE.items() if k != "headers"}
        self.assertEqual(self.run_pair(a, dict(a, headers=[])).returncode, 0)

    def test_bad_input(self):
        for bad in ("{", "[]", json.dumps({"env": "x"}), json.dumps(dict(BASE, route=" ")),
                    json.dumps(dict(BASE, headers="Authorization")), json.dumps(dict(BASE, method=3))):
            self.assertEqual(self.run_pair(bad, json.dumps(BASE), raw=True).returncode, 2, bad)

    def test_missing_file_and_usage(self):
        r = subprocess.run([sys.executable, str(SCRIPT), "/nonexistent/a.json", "/nonexistent/b.json"], capture_output=True, text=True)
        self.assertEqual(r.returncode, 2)
        self.assertEqual(subprocess.run([sys.executable, str(SCRIPT)], capture_output=True, text=True).returncode, 2)


if __name__ == "__main__":
    unittest.main()
