#!/usr/bin/env python3
"""Tests for line_leads.py and its wiring into review_checks.sh. Offline."""
import contextlib
import io
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

SCRIPTS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".claude", "skills", "deep-code-review", "scripts")
sys.path.insert(0, SCRIPTS)
import line_leads  # noqa: E402


def rules(path, text):
    return [(number, rule) for number, rule, _ in line_leads.scan(path, text)]


class StrippedIdentity(unittest.TestCase):
    def test_name_used_as_identity(self):
        for path, line in (
            ("a.js", "const userId = email.replace(/[^a-z0-9]/gi, '');"),
            ("a.py", 'key = re.sub(r"[^a-z0-9]+", "-", user.name.lower())'),
            ("a.js", "if (login.replace(/\\W/g, '') === owner) allow();"),
            ("a.rb", "slug = account.name.gsub(/[^a-z0-9]/, '')"),
        ):
            self.assertEqual(rules(path, line), [(1, "stripped-identity")], line)

    def test_plain_names_are_silent(self):
        js = "const %s.replace(/[^a-z0-9]+/g, '-');"
        for path, line in (
            ("a.js", js % "slug = name.toLowerCase()"),
            ("a.js", js % "slug = productName.toLowerCase()"),
            ("a.js", "const key = columnName.replace(/\\W+/g, '_');"),
            ("a.js", "const id = `tab-${name.replace(/[^a-z0-9]/gi, '')}`;"),
            ("a.js", js % "slug = title.toLowerCase()"),
            ("a.py", "slug = re.sub(r'[^a-z0-9]+', '-', name.lower())"),
            ("a.py", "key = re.sub(r'\\W+', '_', field_name)"),
            ("a.rb", "slug = name.downcase.gsub(/[^a-z0-9]+/, '-')"),
        ):
            self.assertEqual(rules(path, line), [], line)
        self.assertEqual(rules("a.js", js % "userKey = email.toLowerCase()"), [(1, "stripped-identity")])

    def test_silent(self):
        for line in (
            "const fileName = userName.replace(/[^a-z0-9]/gi, '_');",
            "const id = title.replace(/[^a-z0-9]/gi, '-');",
            "el.textContent = userName.replace(/[^a-z0-9]/gi, '');",
            "const userId = email.replace(/[^a-z0-9]/gi, (c) => encode(c));",
            "const userId = email.trim().toLowerCase();",
        ):
            self.assertEqual(rules("a.js", line), [], line)


def stand_in(host, port):
    if host.startswith("gone."):
        raise socket.gaierror(socket.EAI_NONAME, "no such name")
    if host.startswith("slow."):
        raise socket.gaierror(socket.EAI_AGAIN, "try again")
    return []


class DeadHost(unittest.TestCase):
    def run_on(self, text, lookup=stand_in):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "README.md")
            with open(path, "w") as handle:
                handle.write(text)
            out = io.StringIO()
            with mock.patch.object(socket, "getaddrinfo", lookup), mock.patch.object(sys, "stdin", io.StringIO(path)), contextlib.redirect_stdout(out):
                line_leads.main(["--hosts"])
            return [row.split("\t", 1)[1] for row in out.getvalue().splitlines()]

    def test_one_row_per_missing_name(self):
        rows = self.run_on("https://gone.acme.dev/a\nhttp://u@gone.acme.dev:8/b https://here.acme.dev\n")
        self.assertEqual(rows, ["1\tdead-host\tno such name, no address found: gone.acme.dev (1 more places)"])

    def test_private_and_templated_names_are_not_asked(self):
        asked = []
        self.run_on("http://localhost http://10.0.0.1 http://db.internal http://db.svc http://nas.home http://wiki.private http://host.localdomain http://1.168.192.in-addr.arpa https://gone.example.com https://gone.${TLD} https://gone.<you>.dev", lambda h, p: asked.append(h))
        self.assertEqual(asked, [])

    def test_no_answer_is_never_dead(self):
        self.assertEqual(self.run_on("https://slow.acme.dev"), ["0\tnot-checked\t1 host name(s) not checked (no clear answer, or over 200)"])

        def offline(host, port):
            raise socket.gaierror(socket.EAI_NONAME, "offline")

        self.assertEqual(self.run_on("https://gone.acme.dev", offline), ["0\tnot-checked\tname service gave no answer: web addresses were not checked"])


class Hub(unittest.TestCase):
    def test_rows_reach_the_hub(self):
        with tempfile.TemporaryDirectory() as repo, tempfile.TemporaryDirectory() as copy:
            scripts = shutil.copytree(SCRIPTS, os.path.join(copy, "s"))
            path = os.path.join(scripts, "line_leads.py")
            with open(path) as handle:
                source = handle.read()
            fake = "def _fake(host, port):\n    if host.startswith('gone.'):\n        raise socket.gaierror(socket.EAI_NONAME, 'x')\n\n\nsocket.getaddrinfo = _fake\n\n\n"
            with open(path, "w") as handle:
                handle.write(source.replace('if __name__ == "__main__":', fake + 'if __name__ == "__main__":'))

            def git(*args):
                subprocess.run(["git", "-C", repo, "-c", "user.name=t", "-c", "user.email=t@example.com", *args], check=True, capture_output=True)
            git("init", "-q")
            git("commit", "-q", "--allow-empty", "-m", "base")
            with open(os.path.join(repo, "a.js"), "w") as handle:
                handle.write("const userId = email.replace(/[^a-z0-9]/gi, '');\n")
            with open(os.path.join(repo, "README.md"), "w") as handle:
                handle.write("see https://gone.acme.dev\n")
            git("add", "a.js", "README.md")
            git("commit", "-q", "-m", "add")

            def found(**env):
                run = subprocess.run(["bash", os.path.join(scripts, "review_checks.sh"), "--repo", repo, "--base", "HEAD~1", "--only", "line-leads"],
                                     capture_output=True, text=True, env={**os.environ, "REVIEW_DEAD_HOSTS": "", "REVIEW_OFFLINE": "", **env})
                return sorted((r["file"], r["line"], r["rule"]) for r in json.loads(run.stdout) if r["tool"] == "line-leads")

            code = ("a.js", 1, "stripped-identity")
            self.assertEqual(found(), [code])
            self.assertEqual(found(REVIEW_DEAD_HOSTS="1"), [("README.md", 1, "dead-host"), code])
            self.assertEqual(found(REVIEW_DEAD_HOSTS="1", REVIEW_OFFLINE="1"), [code])


if __name__ == "__main__":
    unittest.main()
