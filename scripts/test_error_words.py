#!/usr/bin/env python3
"""The words of a failed request never reach a row, a report or a log line, only the class of the error: Python and curl quote the token, or a proxy with
its sign-in, in them. No connection leaves the machine, made-up values. Run: python3 scripts/test_error_words.py"""
import contextlib
import http.client
import http.server
import io
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

K = Path(__file__).resolve().parent.parent / ".claude/skills"
sys.dont_write_bytecode = True
sys.path[:0] = [str(K / "deep-code-review/scripts"), str(K / "agentic-delivery/scripts")]
import dependency_currency as dc  # noqa: E402
import gh_rest  # noqa: E402
import pipeline_profile  # noqa: E402

V = "Zq9madeup123xy"  # a made-up token or password
CLOSED = "http://127.0.0.1:1"
PROXIES = {"ValueError": f"http:/bot:{V}@127.0.0.1:1", "InvalidURL": f"http://bot:{V}"}  # with one slash, and without a host


def env(**more):
    """This environment without a proxy or a token, plus `more`."""
    return {k: v for k, v in os.environ.items() if not k.lower().endswith("_proxy") and k not in ("GH_TOKEN", "GITHUB_TOKEN")} | more


class Refuses(http.server.BaseHTTPRequestHandler):
    """A proxy that wants a sign-in and quotes one."""

    def do_CONNECT(self):
        self.send_error(407, V)

    def log_message(self, *a):
        pass


class Words(unittest.TestCase):
    def report(self, files):
        """What dependency_currency.py prints for these files when nothing can be reached."""
        out = io.StringIO()
        with tempfile.TemporaryDirectory() as t, mock.patch.object(dc.net, "get", side_effect=OSError("offline")), mock.patch.object(sys, "stdin", io.StringIO("\n".join(files) + "\n")):
            for n, x in files.items():
                Path(t, n).write_text(x)
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
                dc.main(["--root", t, "--stdin", "--json"])
        return out.getvalue()

    def test_dependency_currency_request(self):
        def words(**e):
            with mock.patch.dict(os.environ, env(**e), clear=True), mock.patch.object(urllib.request, "_opener", None), mock.patch.object(dc, "BACKOFF", 0):
                with self.assertRaises(OSError) as x:
                    dc.Net().get("https://api.github.com/repos/o/r/tags")
            return str(x.exception)
        for t in "GH_TOKEN", "GITHUB_TOKEN":
            self.assertEqual(words(https_proxy=CLOSED, **{t: V + "\n"}), "api.github.com: ConnectionRefusedError")  # the line break of a token file is cut off
            self.assertEqual(words(https_proxy=CLOSED, **{t: V + "\nx"}), "api.github.com: ValueError")
        for name, proxy in PROXIES.items():
            self.assertEqual(words(https_proxy=proxy), f"api.github.com: {name}")
        for e, want in ((urllib.error.URLError(OSError(f"Tunnel connection failed: 407 no {V}")), "Tunnel connection failed: 407"), (http.client.BadStatusLine(V), "BadStatusLine")):
            with mock.patch.object(urllib.request, "urlopen", side_effect=e):
                self.assertEqual(words(), f"api.github.com: {want}")

    def test_yarn_lock_with_a_git_address(self):
        """The name of a block was cut at its last `@`, so the sign-in stood in it, without the `@` by which redact() finds one."""
        block = '"{0}":\n  version "1.0.0"\n\n'
        lock = "# yarn lockfile v1\n\n\n" + "".join(block.format(k) for k in (f"acme@git+https://bot:{V}@h.example.com/a.git", f"@s/b@https://{V}@h.example.com/b.tgz", "@s/c@^1.0.0", "d@npm:e@1"))
        self.assertEqual([n for n, _ in dc.p_yarn_lock(lock) if "://" not in n], ["@s/c", "d@npm:e"])
        out = self.report({"yarn.lock": lock})
        self.assertIn("acme@git+https://", out)
        self.assertNotIn(V, out)

    def test_a_lock_made_for_a_git_address(self):
        """The drift row quotes what the lock holds."""
        out = self.report({"package.json": json.dumps({"dependencies": {"acme": "^1.0.0"}}),
                           "package-lock.json": json.dumps({"lockfileVersion": 1, "dependencies": {"acme": {"version": f"git+https://bot:{V}@h.example.com/acme.git#abc"}}})})
        self.assertIn("git+https://***@h.example.com/acme.git", out)
        self.assertNotIn(V, out)

    def test_pipeline_profile(self):
        for e, want in ((ValueError(f"Invalid header value b'Bearer {V}'"), "ValueError"), (http.client.InvalidURL(f"nonnumeric port: '{V}'"), "InvalidURL"),
                        (urllib.error.URLError(f"proxy {V}"), "URLError"), (urllib.error.URLError(ConnectionRefusedError(V)), "ConnectionRefusedError"), (http.client.IncompleteRead(b""), "IncompleteRead"),
                        (urllib.error.URLError(OSError(f"Tunnel connection failed: 407 no {V}")), "Tunnel connection failed: 407")):
            limits = pipeline_profile.fetch_bundle("o/r", {}, 1, opener=mock.Mock(side_effect=e))["limits"]
            self.assertEqual(limits, [f"GitHub API unreachable or cut short: {want}. Re-run with the same --data file to resume."])
        with tempfile.TemporaryDirectory() as t:  # the line break of a token file is cut off, so the row names the real cause
            p = subprocess.run([sys.executable, pipeline_profile.__file__, "profile", "--repo", "o/r", "--root", t], cwd=t, env=env(https_proxy=CLOSED, GH_TOKEN=V + "\n"), capture_output=True, text=True)
        self.assertIn("cut short: ConnectionRefusedError.", p.stdout + p.stderr)

    def test_curl_of_gh_rest(self):
        with tempfile.TemporaryDirectory() as t:
            Path(t, "curl").write_text(f"#!/bin/sh\necho \"curl: (5) Unsupported proxy syntax in 'bot:{V}'\" >&2\nexit 5\n")
            Path(t, "curl").chmod(0o755)
            with mock.patch.dict(os.environ, PATH=f"{t}:/usr/bin:/bin"):
                self.assertEqual(gh_rest._curl("https://api.github.com/x", V, "GET", None, 9), (5, "", "curl exit 5", None))

    def test_deploy_checks(self):
        url = "https://127.0.0.1:2/"
        proxy = http.server.HTTPServer(("127.0.0.1", 0), Refuses)
        self.addCleanup(proxy.server_close)
        self.addCleanup(proxy.shutdown)
        threading.Thread(target=proxy.serve_forever, daemon=True).start()
        with tempfile.TemporaryDirectory() as t:
            Path(t, "c.json").write_text(json.dumps({"urls": [url], "rollback": ["true"], "attempts": 1}))
            for name, address in {**PROXIES, "Tunnel connection failed: 407": f"http://127.0.0.1:{proxy.server_port}"}.items():
                for cmd, want in ((["surface_check.py", "served", "--url", url, "--expect-sha", "abcdef1234", "--probe", "header:x-sha"], f"could not be fetched: {name}\n"),
                                  (["post_deploy_check.py", "--config", t + "/c.json"], f"FAIL {url} {name} ")):
                    p = subprocess.run([sys.executable, K / "agentic-delivery/scripts" / cmd[0], *cmd[1:]], cwd=t, env=env(https_proxy=address), capture_output=True, text=True)
                    self.assertIn(want, p.stdout + p.stderr)
                    self.assertNotIn(V, p.stdout + p.stderr)


if __name__ == "__main__":
    unittest.main()
