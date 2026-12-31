#!/usr/bin/env python3
"""A dropped seat or twin quotes what came back, so a used-up limit does not look like a format fault (#2795). Stdlib only."""
import json, subprocess, sys, tempfile, time, unittest
from pathlib import Path

SK = Path(__file__).resolve().parent.parent / ".claude/skills/idea-critic/scripts"
sys.path.insert(0, str(SK))
import veche  # noqa: E402

LIMIT = "usage limit reached,\n  resets 6:30am"
FAKE = """import json, sys
who, code, text = sys.argv[1], int(sys.argv[2]), json.load(open(sys.argv[3]))
if (who == "twin") == ("LENS: evil-twin " in sys.stdin.read()):
    sys.stdout.buffer.write(text.encode("utf-8", "surrogateescape")); print("signed in as jane@example.com", file=sys.stderr); sys.exit(code)
print(json.dumps({"verdict": "REVISE", "claims": [], "would_change_it": "w"}))
"""


def council(who, code, text=LIMIT):
    """The finished run of a council in which `who` ("seats" or "twin") answers `text` and ends with `code`."""
    d = Path(tempfile.mkdtemp())
    (d / "fake.py").write_text(FAKE)
    (d / "text.json").write_text(json.dumps(text))
    return subprocess.run([sys.executable, str(SK / "veche.py"), "--cmd", f"{sys.executable} {d / 'fake.py'} {who} {code} {d / 'text.json'}", "--twin",
                        "--claim", "c", "--steelman", "s", "--root", str(d), "--review-date", "2030-01-31"], capture_output=True, text=True)


def dropped(*a):
    """The dropped rows of that council."""
    return json.loads(council(*a).stdout)["dropped"]


class RawReply(unittest.TestCase):
    def test_a_reply_without_json_is_quoted_on_one_line(self):
        self.assertEqual({w for _, w in dropped("seats", 0)}, {"malformed answer: no JSON object; raw: usage limit reached, resets 6:30am"})
        self.assertEqual(dropped("twin", 0), [["evil-twin", "unparseable or empty dissent; raw: usage limit reached, resets 6:30am"]])

    def test_a_failed_command_quotes_its_reply_and_its_errors(self):
        want = "cmd exit 1; raw: usage limit reached, resets 6:30am; stderr: signed in as ***"
        self.assertEqual({w for _, w in dropped("seats", 1)}, {want})
        self.assertEqual(dropped("twin", 1), [["evil-twin", want]])

    def test_the_quote_stands_in_the_dropped_rows_only(self):
        r = council("seats", 1)
        rec = json.loads(r.stdout)
        self.assertEqual((rec["reason"], rec["what_would_change_it"]), ("cmd exit 1", ["rerun after fixing: cmd exit 1"]))
        self.assertNotIn("usage limit", r.stderr)

    def test_an_empty_reply_is_named(self):
        self.assertEqual(dropped("twin", 0, ""), [["evil-twin", "unparseable or empty dissent; raw: (empty)"]])

    def test_a_reply_that_is_not_utf8_is_quoted_too(self):
        for who in ("seats", "twin"):  # \udcfc is written as the single byte 0xFC, a Latin-1 "u" with two dots
            for _, why in dropped(who, 0, "Limit f\udcfcr heute"):
                self.assertIn("; raw: Limit f\ufffdr heute", why)

    def test_colour_codes_and_control_characters_go_before_the_masking(self):
        key = "sk-ant-" + "api03-Ab1Cd2Ef3Gh4_Ij5Kl6Mn7Op8-" + "Qr9St0Uv1Wx2_"
        self.assertEqual(veche.quoted("raw", f"\x1b[31mkey \x1b[1;32m{key}\x1b[0m\x00 refused\x1b[2J"), "; raw: key *** refused")

    def test_a_long_text_without_a_space_takes_no_time(self):
        start = time.perf_counter()
        self.assertEqual(veche.quoted("raw", "a" * 60_000), "; raw: " + "a" * 300)
        self.assertLess(time.perf_counter() - start, 5)

    def test_keys_and_passwords_are_masked_before_the_cut(self):
        for text, want in (("Invalid API key: " + "abc123" + "def456", "Invalid API key: ***"), ("x sk-ant-" + "a1" * 30 + " y", "x *** y"),
                           ("Authorization: Bearer " + "Zx9" * 9, "Authorization: Bearer ***"), ('{"api_key": "hunter22hunter"}', '{"api_key": "***"}'),
                           ("https://jane:pw@example.com/x", "https://***@example.com/x"), ("jane@example.com's limit", "***'s limit"),
                           (str(Path.home()) + "/x: no such file", "~/x: no such file"), ("a skeptical-approach, basic instructions", None),
                           ("push hf_" + "aB3" * 11, "push hf_***"), ("https://hooks.example.com/T01/B02/" + "Qw7" * 8, "https://hooks.example.com/T01/B02/***"),
                           ("run --password hunter22 now", "run --password *** now"), ("model claude-haiku-4-5-20251001 not found, 100000000000000000000 of 5", None)):
            self.assertEqual(veche.quoted("raw", text), "; raw: " + (want or text))
        cut = veche.quoted("raw", "a" * 290 + " ghp_" + "b2" * 20)
        self.assertNotIn("ghp_", cut)
        self.assertLessEqual(len(cut), len("; raw: ") + 300)


if __name__ == "__main__":
    unittest.main()
