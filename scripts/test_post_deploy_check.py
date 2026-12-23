#!/usr/bin/env python3
"""Tests: post_deploy_check.py passes, rolls back on failure, stops loud when rollback fails, fails closed on bad config, never runs a command under platform_rollback."""
import http.server
import json
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path

PDC = Path(__file__).resolve().parent.parent / ".claude/skills/agentic-delivery/scripts/post_deploy_check.py"


class H(http.server.BaseHTTPRequestHandler):
    hits = 0

    def do_GET(self):
        if self.path == "/flaky":
            H.hits += 1
        if self.path == "/redir":
            self.send_response(302)
            self.send_header("Location", "/ok")
            self.end_headers()
            return
        self.send_response(200 if self.path == "/ok" or (self.path == "/flaky" and H.hits >= 2) else 503)
        self.end_headers()

    def log_message(self, *a):
        pass


class PostDeploy(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = http.server.HTTPServer(("127.0.0.1", 0), H)
        cls.base = f"http://127.0.0.1:{cls.srv.server_port}"
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()

    def run_cfg(self, cfg, raw=None, write=True):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "c.json"
            if write:
                f.write_text(raw if raw is not None else json.dumps(cfg))
            marker = Path(d) / "rolled"
            if isinstance(cfg, dict) and "MARK" in json.dumps(cfg):
                cfg = json.loads(json.dumps(cfg).replace("MARK", str(marker)))
                f.write_text(json.dumps(cfg))
            r = subprocess.run([sys.executable, str(PDC), "--config", str(f)], capture_output=True, text=True)
            return r.returncode, r.stdout + r.stderr, marker.exists()

    def touch(self):
        return [sys.executable, "-c", "import pathlib;pathlib.Path('MARK').touch()"]

    def test_pass(self):
        rc, out, rolled = self.run_cfg({"urls": [self.base + "/ok"], "rollback": self.touch()})
        self.assertEqual((rc, rolled), (0, False))
        self.assertIn("PASS", out)

    def test_fail_and_rollback(self):
        rc, out, rolled = self.run_cfg({"urls": [self.base + "/ok", self.base + "/bad"], "interval": 0, "rollback": self.touch()})
        self.assertEqual((rc, rolled), (1, True))
        self.assertIn("FAIL", out)
        self.assertIn("ROLLBACK-OK", out)

    def test_retry_recovers_without_rollback(self):
        H.hits = 0
        rc, out, rolled = self.run_cfg({"urls": [self.base + "/flaky"], "attempts": 3, "interval": 0, "rollback": self.touch()})
        self.assertEqual((rc, rolled), (0, False))

    def test_all_attempts_fail_names_count(self):
        rc, out, rolled = self.run_cfg({"urls": [self.base + "/bad"], "attempts": 2, "interval": 0, "rollback": self.touch()})
        self.assertEqual((rc, rolled), (1, True))
        self.assertIn("after 2 attempts", out)

    def test_new_field_validation(self):
        for k, v in (("attempts", 0), ("attempts", 1.5), ("interval", -1), ("interval", "x"), ("rollback_timeout", 0)):
            self.assertEqual(self.run_cfg({"urls": [self.base + "/ok"], "rollback": ["x"], k: v})[0], 2, (k, v))

    def test_redirect_is_status_not_followed(self):
        rc, out, rolled = self.run_cfg({"urls": [self.base + "/redir"], "attempts": 1, "rollback": self.touch()})
        self.assertEqual((rc, rolled), (1, True))
        self.assertIn("status 302", out)
        rc, out, rolled = self.run_cfg({"urls": [self.base + "/redir"], "expected_status": [302], "rollback": self.touch()})
        self.assertEqual((rc, rolled), (0, False))

    def test_expected_status_rejects_other_2xx(self):
        rc, out, _ = self.run_cfg({"urls": [self.base + "/ok"], "attempts": 1, "expected_status": [204], "rollback": self.touch()})
        self.assertEqual(rc, 1)

    def test_rollback_timeout_exits_3(self):
        sleeper = [sys.executable, "-c", "import time;time.sleep(30)"]
        rc, out, _ = self.run_cfg({"urls": [self.base + "/bad"], "attempts": 1, "rollback_timeout": 0.5, "rollback": sleeper})
        self.assertEqual(rc, 3)
        self.assertIn("ROLLBACK-FAILED", out)

    def test_rollback_binary_missing_exits_3(self):
        rc, out, _ = self.run_cfg({"urls": [self.base + "/bad"], "attempts": 1, "rollback": ["/nonexistent-dir/no-such-bin"]})
        self.assertEqual(rc, 3)

    def test_rollback_fails(self):
        rc, out, _ = self.run_cfg({"urls": [self.base + "/bad"], "interval": 0, "rollback": [sys.executable, "-c", "raise SystemExit(7)"]})
        self.assertEqual(rc, 3)
        self.assertIn("ROLLBACK-FAILED", out)

    def test_no_config_and_invalid(self):
        self.assertEqual(self.run_cfg(None, write=False)[0], 2)
        self.assertEqual(self.run_cfg(None, raw="{")[0], 2)
        self.assertEqual(self.run_cfg({"urls": ["file:///etc/passwd"], "rollback": ["x"]})[0], 2)
        self.assertEqual(self.run_cfg({"urls": [self.base + "/ok"]})[0], 2)  # no rollback, no platform_rollback

    def test_platform_rollback_never_runs_command(self):
        rc, out, rolled = self.run_cfg({"urls": [self.base + "/bad"], "platform_rollback": True, "interval": 0, "rollback": self.touch()})
        self.assertEqual((rc, rolled), (1, False))
        self.assertIn("PLATFORM-ROLLBACK", out)
        self.assertEqual(self.run_cfg({"urls": [self.base + "/ok"], "platform_rollback": True})[0], 0)


if __name__ == "__main__":
    unittest.main()
