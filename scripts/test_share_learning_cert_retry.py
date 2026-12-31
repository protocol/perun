"""share_learning.py retries a `gh` call once with the system CA file after the macOS sandbox TLS error.

`gh` is a fake script named by $GH: it records each call and the SSL_CERT_FILE it saw, then fails or succeeds
as the case asks. No real `gh` call and no network; everything is written to a temporary directory.
"""
import contextlib
import io
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / ".claude/skills" / s / "scripts") for s in ("contribution", "agentic-delivery")]
import gh_rest
import perun_policy
import share_learning

FAKE = """#!/bin/sh
echo "$2 ${SSL_CERT_FILE:-unset}" >> "$FAKE_LOG"
if [ -n "${FAKE_OK:-}" ]; then
  echo "$FAKE_ERR" >&2
elif [ "${SSL_CERT_FILE:-}" != "$FAKE_PEM" ] || [ -n "${FAKE_ALWAYS:-}" ]; then
  echo "$FAKE_ERR" >&2; exit 1
fi
[ "$2" = list ] && echo "[]" || echo "https://github.com/protocol/perun/issues/1"
"""
TLS_ERR = "tls: failed to verify certificate: x509: OSStatus -26276"


class CertRetry(unittest.TestCase):
    def run_share(self, err=TLS_ERR, pem_exists=True, **env):
        with tempfile.TemporaryDirectory() as d:
            gh, pem, calls = Path(d, "gh"), Path(d, "cert.pem"), Path(d, "calls")
            gh.write_text(FAKE)
            gh.chmod(0o755)
            if pem_exists:
                pem.write_text("")
            Path(d, ".banlist.local.txt").write_text("Acme Capital\n")
            Path(d, ".banlist.txt").write_text("Acme Capital\n")
            base = {k: v for k, v in os.environ.items() if k != "SSL_CERT_FILE"}
            base.update(GH=str(gh), FAKE_LOG=str(calls), FAKE_PEM=str(pem), FAKE_ERR=err, BANLIST_DIR=d,
                        PERUN_LEDGER=f"{d}/ledger", PERUN_RATE_FILE=f"{d}/rate", GH_HOST="", **env)
            out, errs = io.StringIO(), io.StringIO()
            with mock.patch.dict(os.environ, base, clear=True), \
                    mock.patch.object(gh_rest, "CERT_PEM", str(pem), create=True), \
                    mock.patch.object(perun_policy, "load", return_value={"share_learnings": "auto"}), \
                    contextlib.redirect_stdout(out), contextlib.redirect_stderr(errs):
                rc = share_learning.main(["--text", "Retry a failed call once.", "--send"])
            self.assertTrue(calls.exists(), f"rc={rc} {out.getvalue()} {errs.getvalue()}")
            seen = [line.split(" ", 1) for line in calls.read_text().splitlines()]
            return rc, [(verb, "unset" if cert == "unset" else "pem" if cert == str(pem) else cert)
                        for verb, cert in seen], errs.getvalue()

    def test_retries_each_call_once_and_says_so(self):
        rc, seen, err = self.run_share()
        self.assertEqual(rc, 0, err)
        self.assertEqual(seen, [("list", "unset"), ("list", "pem"), ("create", "unset"), ("create", "pem")])
        self.assertEqual(err.count("retrying once with SSL_CERT_FILE="), 2)

    def test_still_failing_is_not_retried_again(self):
        rc, seen, _ = self.run_share(FAKE_ALWAYS="1")
        self.assertEqual((rc, seen), (2, [("list", "unset"), ("list", "pem")]))

    def test_no_retry(self):
        for name, kwargs, first in (("other error", {"err": "HTTP 401"}, "unset"),
                                    ("no CA file", {"pem_exists": False}, "unset"),
                                    ("SSL_CERT_FILE set", {"SSL_CERT_FILE": "/x"}, "/x")):
            with self.subTest(name):
                rc, seen, err = self.run_share(**kwargs)
                self.assertEqual((rc, seen), (2, [("list", first)]))
                self.assertNotIn("retrying", err)

    def test_successful_create_runs_once(self):
        with mock.patch.object(gh_rest, "TLS", gh_rest.re.compile("warning")):
            rc, seen, _ = self.run_share(FAKE_OK="1", err="warning")
        self.assertEqual((rc, seen), (0, [("list", "unset"), ("create", "unset")]))


if __name__ == "__main__":
    unittest.main()
