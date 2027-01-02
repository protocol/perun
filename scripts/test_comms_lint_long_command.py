#!/usr/bin/env python3
"""comms_lint warns (never fails) when a one-line command meant to be pasted is longer than 80 characters."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".claude", "skills", "communication-structure", "scripts"))
import comms_lint  # noqa: E402

LONG = "python3 scripts/run_the_long_job.py --input data/export-of-the-week.csv --output reports/summary.csv --apply"


def hits(text):
    res = comms_lint.lint("message", text)
    return [h["line"] for r in res["rules"] if r["rule"] == "longcommand" for h in r["hits"]], res["ok"]


class LongCommand(unittest.TestCase):
    def test_warns_and_never_fails_the_draft(self):
        for text, line in ((f"Start the job.\n\n```bash\n# from the repo root\n{LONG}\n```\n", 5),
                           (f"Start the job.\n\n```sh\n$ {LONG}\n```\n", 4),
                           (f"Start the job.\n\n! {LONG}\n", 3),
                           (f"Please run `{LONG}` today.\n", 1)):
            self.assertEqual(hits(text), ([line], True), text)

    def test_stays_silent(self):
        url = "https://example.com/" + "a" * 90
        for text in (f"```bash\n{LONG[:80]}\n```\n",
                     f"```bash\ncd /srv/app\n{LONG}\n```\n",
                     f"```bash\n{LONG[:60]} \\\n  {LONG[60:]}\n```\n",
                     f"```\n{LONG}\n```\n",
                     f"```text\n{LONG}\n```\n",
                     f"```console\n$ ls\n{LONG}\n```\n",
                     f"```bash\n{url}\n```\n",
                     f"See the log line `{LONG}` above.\n",
                     f"Open {url} and read it.\n"):
            self.assertEqual(hits(text)[0], [], text)


if __name__ == "__main__":
    unittest.main()
