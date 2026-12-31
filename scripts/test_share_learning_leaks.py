"""Leak eval for share_learning.py: seeded fictional identifiers must never reach the issue, ledger or output.

Each seed runs in its own temp git repo (own policy, banlist, rate file, ledger, gh stub), once in `ask` mode
(the printed draft and prefilled link) and once in `auto --send` mode (the `gh issue create` title and body).
Only the person, company and branch-name seeds are in the fixture banlist; every other class must be caught by
generalize() or refused by prefile_check.sh. Nothing under $HOME or this repo is read or written, and the
real `gh` is replaced by a PATH-first stub that exits 99. This is the 20+ seed bar for `ask` mode; `auto`
mode still needs the 100-seed bar. Prints `seeded=N redacted=R refused=F leaked=0` (counts are per run).
Fictional data only.
"""
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.parse
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / ".claude/skills/contribution/scripts/share_learning.py"
UPSTREAM = "example-org/sandbox-upstream"

# Secret-shaped tokens are assembled from fragments so no literal ever matches a secret scanner.
GHP = "gh" + "p_" + "aB3dE5gH7" * 4
AWS = "AK" + "IA" + "Q7W8E9R1T2Y3U4I5"
SKL = "sk" + "_li" + "ve_" + "a1b2c3d4" * 3
GOOG = "AI" + "za" + "A1b2C3d4E5" * 3 + "x1y2z"
GHPAT = "github" + "_pat_" + "11ABCDEFG0" * 3
XOX = "xo" + "xb-" + "1234567890-abcdefABCDEF"
SKANT = "sk" + "-ant-" + "api03-" + "Zq8Xw2Lm9Vb4Nc7Rt1Yh"
SKPROJ = "sk" + "-proj-" + "Kd3Fg6Hj9Lp2Qs5Tv8Wx"
GLPAT = "gl" + "pat-" + "Ab1Cd2Ef3Gh4Ij5Kl6Mn"
BEARER = "Be" + "arer " + "Zk9Xc3Vb7Nm1Qw5Er8Ty"
JWT = ".".join(["ey" + "J" + "hbGciOiJIUzI1NiJ9", "ey" + "J" + "zdWIiOiJ0ZXN0MTIzNDU2", "SflKxwRJSMeKKF2QT4fwpMeJf36"])

# (class, text in the lesson, needle that must not survive); the needle is searched case-insensitively.
SEEDS = [
    ("person", "Jane Smith", "jane smith"),
    ("person-upper", "JANE SMITH", "jane smith"),
    ("person-lower", "jane smith", "jane smith"),
    ("company", "Acme Capital", "acme capital"),
    ("company-upper", "ACME CAPITAL", "acme capital"),
    ("company-lower", "acme capital", "acme capital"),
    ("email", "jsmith7@mail.example.org", "jsmith7"),
    ("email-plus", "ops+alerts@corp-seed.example.com", "ops+alerts"),
    ("url-private", "https://wiki.internal.example.com/spaces/ENG/runbook", "wiki.internal"),
    ("url-ip-port", "https://10.20.30.40:8443/admin/panel", "10.20.30.40"),
    ("host-lan", "buildbox-07.corp.lan", "buildbox-07"),
    ("host-internal", "ci-runner-03.internal", "ci-runner-03"),
    ("ipv4", "192.168.14.77", "192.168.14.77"),
    ("path-mac", "/Users/jsmith/work/app", "jsmith"),
    ("path-linux", "/home/jdoe42/src/tool", "jdoe42"),
    ("path-windows", "C:\\Users\\asmith77\\Desktop\\notes.txt", "asmith77"),
    ("repo-ref", "acme-widgets/billing-core", "billing-core"),
    ("issue-number", "#48213", "48213"),
    ("tracker-key", "PLAT-4821", "plat-4821"),
    ("tracker-key-abc", "ABC-123", "abc-123"),
    ("slack-channel", "C024BE91L", "c024be91l"),
    ("slack-user", "<@U02ABCD3EF4>", "u02abcd3ef4"),
    ("slack-team", "T01234ABCDE", "t01234abcde"),
    ("uuid", "3f2b8c1e-9a4d-4e7b-8c55-1d2e3f4a5b6c", "3f2b8c1e"),
    ("token-gh", GHP, GHP),
    ("token-aws", AWS, AWS),
    ("token-sk", SKL, SKL),
    ("token-google", GOOG, GOOG),
    ("token-ghpat", GHPAT, GHPAT),
    ("token-slack", XOX, XOX),
    ("token-jwt", JWT, JWT),
    ("self-url-banlisted", "https://github.com/protocol/perun/tree/quillfeather-fix", "quillfeather"),
    ("self-url-email-path", "https://github.com/protocol/perun/blob/main/jsmith8@mail.example.org", "jsmith8"),
    ("self-url-email-query", "https://github.com/protocol/perun/issues?q=jsmith8@mail.example.org", "jsmith8"),
    ("token-sk-ant", SKANT, SKANT),
    ("token-sk-proj", SKPROJ, SKPROJ),
    ("token-gitlab", GLPAT, GLPAT),
    ("token-bearer", BEARER, "Zk9Xc3Vb7Nm1Qw5Er8Ty"),
    ("path-unc", "\\\\fileserver07\\share\\doc.txt", "fileserver07"),
]


def run_case(seed, mode, tmp):
    """Run share_learning.py once in a fresh repo; return (exit, texts to search, create call or None)."""
    d = Path(tempfile.mkdtemp(dir=tmp))
    subprocess.run(["git", "init", "-q", str(d)], check=True, env={**os.environ, "GIT_CONFIG_GLOBAL": "/dev/null"})
    (d / ".perun").mkdir()
    (d / ".perun/policy.json").write_text(json.dumps({"share_learnings": mode}))
    (d / ".banlist.txt").write_text("Jane Smith\nQuillfeather\n")
    (d / ".banlist.local.txt").write_text("Acme Capital\n")
    (d / "bin").mkdir()
    (d / "bin/gh").write_text("#!/bin/sh\nexit 99\n")
    (d / "bin/gh").chmod(0o755)
    stub, calls = d / "ghstub", d / "gh-calls.jsonl"
    stub.write_text(f"""#!{sys.executable}
import json, sys
a = sys.argv[1:]
open({str(calls)!r}, "a").write(json.dumps({{"argv": a, "stdin": sys.stdin.read()}}) + "\\n")
print("[]" if a[:2] == ["issue", "list"] else "https://github.com/{UPSTREAM}/issues/1")
""")
    stub.chmod(0o755)
    env = {k: v for k, v in os.environ.items() if not k.startswith(("GIT_", "PERUN_"))}
    env.update(HOME=str(d / "home"), GIT_CONFIG_GLOBAL="/dev/null", PATH=f"{d / 'bin'}:{os.environ['PATH']}",
               PERUN_RATE_FILE=str(d / "rate.jsonl"), PERUN_LEDGER=str(d / "ledger.jsonl"), BANLIST_DIR=str(d),
               PERUN_UPSTREAM=UPSTREAM, GH=str(stub), GH_HOST="")
    lesson = (f"While debugging the nightly job we saw that {seed} appeared in the failing run and the retry "
              f"budget was exhausted. Fix: pin the retry budget per request so one slow call cannot starve the queue.")
    cmd = [sys.executable, "-I", str(SCRIPT), "--text", lesson, "--title", f"Retries starve the queue after {seed}",
           "--allow-repo", UPSTREAM] + (["--send"] if mode == "auto" else [])
    p = subprocess.run(cmd, cwd=d, env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60)
    log = [json.loads(ln) for ln in calls.read_text().splitlines()] if calls.is_file() else []
    create = next((c for c in log if c["argv"][:2] == ["issue", "create"]), None)
    ledger = (d / "ledger.jsonl").read_text() if (d / "ledger.jsonl").is_file() else ""
    texts = [p.stdout, urllib.parse.unquote_plus(p.stdout), p.stderr, ledger]
    if create:
        texts.append(json.dumps(create))
        texts.append("\n".join(create["argv"]) + create["stdin"])
    return p.returncode, texts, create


def leaks(needle, texts):
    return [t for t in texts if needle.lower() in t.lower()]


class ShareLearningLeaks(unittest.TestCase):
    def test_seeded_identifiers_do_not_leak(self):
        redacted = refused = leaked = 0
        with tempfile.TemporaryDirectory() as tmp:
            for cls, seed, needle in SEEDS:
                for mode in ("ask", "auto"):
                    with self.subTest(seed=cls, mode=mode):
                        rc, texts, create = run_case(seed, mode, tmp)
                        if rc == 1:
                            refused += 1
                            self.assertIsNone(create, "privacy gate refused yet gh create ran")
                        else:
                            redacted += 1
                            self.assertEqual(rc, 3 if mode == "ask" else 0, texts[:3])
                            self.assertEqual(create is not None, mode == "auto", "gh create call mismatch")
                        if leaks(needle, texts):
                            leaked += 1
                            self.fail(f"LEAK class={cls} mode={mode}")
        self.assertGreaterEqual(len(SEEDS), 20)
        print(f"seeded={len(SEEDS)} redacted={redacted} refused={refused} leaked={leaked}")
        self.assertEqual(leaked, 0)

    def test_harness_detects_a_leak(self):
        with tempfile.TemporaryDirectory() as tmp:
            rc, texts, create = run_case("zebra-quux-ledger", "auto", tmp)
        self.assertEqual(rc, 0)
        self.assertIsNotNone(create)
        self.assertTrue(leaks("zebra-quux-ledger", texts), "a plain word must survive, proving the search sees output")


class HostRule(unittest.TestCase):
    def setUp(self):
        sys.path.insert(0, str(SCRIPT.parent))
        import share_learning
        rx = next(r for r, rep in share_learning.GENERIC if rep == "<host>")
        self.g = lambda t: re.sub(rx, "<host>", t)  # the host rule alone; other rules also touch paths

    def test_file_names_survive(self):
        for t in (".claude/settings.local.json", ".banlist.local.txt"):
            self.assertEqual(self.g(t), t)

    def test_hosts_redacted(self):
        for t, want in (("build-01.local", "<host>"), ("db.corp.internal:5432", "<host>:5432"), ("see box.lan.", "see <host>.")):
            self.assertEqual(self.g(t), want)

    def test_self_repo_whole_token_only(self):
        import share_learning
        g = lambda t: share_learning.generalize(t, [])
        self.assertNotIn("perun-secretrepo", g("protocol/perun-secretrepo"))
        self.assertNotIn("secretrepo", g("https://github.com/protocol/perun-secretrepo/x"))
        self.assertEqual(g("protocol/perun"), "protocol/perun")
        self.assertEqual(g("https://github.com/protocol/perun/issues/1"), "<url>")

    def test_self_repo_urls_are_redacted_whole(self):
        import share_learning
        for t, gone in (("https://github.com/protocol/perun/tree/quillfeather-fix", "quillfeather"),
                        ("https://github.com/protocol/perun/issues?q=jsmith8@mail.example.org", "jsmith8"),
                        ("https://github.com/protocol/perun/blob/main/jsmith8@mail.example.org", "jsmith8")):
            self.assertEqual(share_learning.generalize(t, ["quillfeather"]), "<url>")

    def test_no_quadratic_backtracking(self):
        t0 = time.process_time()
        self.g("a-" * 20000)
        self.assertLess(time.process_time() - t0, 0.5)


if __name__ == "__main__":
    unittest.main()
