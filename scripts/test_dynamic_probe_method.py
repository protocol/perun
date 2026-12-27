#!/usr/bin/env python3
"""dynamic_probe.py rate-limit verdicts speak only about the method sent; --data JSON probes with POST. Stub localhost server only."""
import http.server, json, pathlib, subprocess, sys, threading, unittest
from unittest import mock
from urllib.parse import urlsplit

S = str(pathlib.Path(__file__).resolve().parent.parent / ".claude/skills/deep-code-review/scripts/dynamic_probe.py")
SEEN = []


class H(http.server.BaseHTTPRequestHandler):
    """/login: POST-only, limited after 3 POSTs. /s/CODE answers CODE to both methods. /mix alternates 200 and 401, /mix302 200 and 302."""
    n = {}

    def answer(self, method):
        k = (method, self.path)
        H.n[k] = H.n.get(k, 0) + 1
        SEEN.append((method, self.path, self.headers.get("Content-Type"), self.rfile.read(int(self.headers.get("Content-Length") or 0))))
        if self.path == "/login":
            code = 405 if method == "GET" else (401 if H.n[k] <= 3 else 429)
        elif self.path.startswith("/s/"):
            code = int(self.path[3:])
        elif self.path == "/mix":
            code = 200 if H.n[k] % 2 else 401
        elif self.path == "/mix302":
            code = 200 if H.n[k] % 2 else 302
        else:
            code = 200
        self.send_response(code)
        if 300 <= code < 400:
            self.send_header("Location", "/login" + "#?"[code % 2] + "token=not-for-the-report")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self):
        self.answer("GET")

    def do_POST(self):
        self.answer("POST")

    def log_message(self, *a):
        pass


class Probe(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.base = f"http://127.0.0.1:{cls.srv.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()

    def rate(self, path, *extra):
        H.n.clear()
        SEEN.clear()
        p = subprocess.run([sys.executable, S, *extra, "--rate-endpoint", path, "--burst", "8", self.base], capture_output=True, text=True, timeout=60)
        self.assertEqual(p.returncode, 0, p.stderr)
        rows = [r for r in json.loads(p.stdout) if r["file"] == path]
        self.assertEqual(len(rows), 1, rows)
        return rows[0]["rule"], rows[0]["message"], p.stderr

    def test_get_that_never_reaches_the_app_step_is_not_checked(self):
        for path in ("/login", "/s/401", "/s/403", "/s/404", "/s/405"):
            rule, msg, _ = self.rate(path)
            self.assertEqual(rule, "not-checked", path)
            self.assertIn("GET", msg)
            self.assertIn("404 can be the app's own answer", msg)
        self.assertIn("[405]", self.rate("/login")[1])

    def test_get_redirect_is_not_checked_and_named(self):
        for code in (301, 302, 303, 307, 308):
            rule, msg, _ = self.rate(f"/s/{code}")
            self.assertEqual(rule, "not-checked", code)
            self.assertIn("redirect is often the sign-in page", msg)
            self.assertIn(f"got [{code}] (redirect to /login), so", msg)  # where it went, path only
            self.assertIn("then no limit stopped this burst", msg)
            self.assertIn("404 can be the app's own answer", msg)

    def test_redirect_stays_a_verdict_for_post_and_for_a_mixed_get(self):
        self.assertEqual(self.rate("/s/302", "--data", "{}")[0], "no-rate-limit")
        self.assertEqual(self.rate("/mix302")[0], "no-rate-limit")

    def test_get_verdicts_name_get_only(self):
        for path in ("/s/200", "/mix"):
            rule, msg, _ = self.rate(path)
            self.assertEqual(rule, "no-rate-limit", path)
            self.assertIn("GET only", msg)
        rule, msg, _ = self.rate("/s/429")
        self.assertEqual(rule, "clean")
        self.assertIn("GET only", msg)

    def test_post_sees_the_login_limit_and_warns(self):
        rule, msg, err = self.rate("/login", "--data", '{"user": "jane@example.com"}')
        self.assertEqual(rule, "clean", msg)
        self.assertIn("POST only", msg)
        self.assertIn("real mail", err)
        self.assertIn("money", err)
        posts = [s for s in SEEN if s[0] == "POST"]
        self.assertEqual(len(posts), 8)
        self.assertEqual(posts[0][1:], ("/login", "application/json", b'{"user": "jane@example.com"}'))
        self.assertEqual({s[1] for s in SEEN if s[0] == "POST"}, {"/login"})  # the other probes stay GET

    def test_post_verdicts(self):
        for code in (400, 403, 404, 405, 415, 422):
            rule, msg, _ = self.rate(f"/s/{code}", "--data", "{}")
            self.assertEqual(rule, "not-checked", code)
            self.assertIn("POST", msg)
        for code in (200, 401):
            rule, msg, _ = self.rate(f"/s/{code}", "--data", "{}")
            self.assertEqual(rule, "no-rate-limit", code)
            self.assertIn("POST only", msg)

    def test_every_row_names_its_method(self):
        H.n.clear()
        p = subprocess.run([sys.executable, S, self.base], capture_output=True, text=True, timeout=60)
        for r in json.loads(p.stdout):
            self.assertIn("GET", r["message"])

    def test_sweep_keeps_lead_identity_across_the_new_note(self):
        sys.dont_write_bytecode = True
        sys.path.insert(0, str(pathlib.Path(S).parent))
        from audit_sweep import norm
        old = "attempt-limit: confirm with dynamic_probe.py --rate-endpoint"
        self.assertEqual(norm(old + " (add --data JSON for a POST endpoint)"), old)

    def test_cost_limit_lead_mentions_post(self):
        sys.dont_write_bytecode = True
        sys.path.insert(0, str(pathlib.Path(S).parent))
        from cost_limit_map import MISSING
        self.assertIn("add --data JSON for a POST endpoint", MISSING)

    def test_dropped_unreachable_present_and_redirect_messages_name_get(self):
        sys.dont_write_bytecode = True
        sys.path.insert(0, str(pathlib.Path(S).parent))
        import dynamic_probe as D
        safe = {h: "x" for h in (*D.SECURITY_HEADERS, "x-frame-options")}
        for answer, probes in ((None, (D.probe_inputs, D.probe_headers, D.probe_redirect)), ((200, safe), (D.probe_headers,)),
                               ((302, {"location": "https://evil.example.com"}), (D.probe_redirect,))):
            for probe in probes:
                D.rows.clear()
                with mock.patch.object(D, "req", return_value=answer):
                    probe(urlsplit("http://127.0.0.1"))
                self.assertTrue(D.rows)
                for r in D.rows:
                    self.assertIn("GET", r["message"])

    def test_refusals(self):
        for a in (["--data", "{}", "--rate-endpoint", "/x", "http://example.com"], ["--data", "not json", "--rate-endpoint", "/x", self.base],
                  ["--data", "{}", self.base]):
            SEEN.clear()
            p = subprocess.run([sys.executable, S, *a], capture_output=True, text=True, timeout=60)
            self.assertEqual(p.returncode, 2, a)
            self.assertEqual(SEEN, [], a)


if __name__ == "__main__":
    unittest.main()
