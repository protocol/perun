#!/usr/bin/env python3
"""council_round.py: `new` cuts packet and briefs from the page, `close` writes a record the decision gate accepts."""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILLS = Path(__file__).resolve().parent.parent / ".claude/skills"
SCRIPT = SKILLS / "idea-critic/scripts/council_round.py"
PAGE = SKILLS / "idea-critic/references/in-session.md"
GATE = SKILLS / "agentic-delivery/scripts/decision_gate.py"
ROLES = ("council", "failure", "not-undoable", "hidden-cost", "reader")
RESULTS = ("council", "twin-failure", "twin-not-undoable", "twin-hidden-cost")


def run(*args, script=SCRIPT):
    return subprocess.run([sys.executable, str(script), *args], capture_output=True, text=True, timeout=60)


class Round(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()

    def new(self, *extra, name="release-step"):
        r = run("new", name, "--root", str(self.root), *extra)
        self.assertEqual((r.returncode, "In this order: council" in r.stderr), (0, True), r.stderr)
        folder, = (self.root / ".perun/rounds").glob(f"*-{name}")
        return folder, r.stdout.splitlines()

    def fill(self, folder, **results):
        p = folder / "packet.md"
        p.write_text(re.sub(r"(<!--.*?-->)\n", lambda m: f"{m[1]}\nfilled in\n", p.read_text()).replace("# <the question>", "# Ship it?"))
        for name in RESULTS:
            (folder / f"{name}.md").write_text(results.get(name.replace("-", "_"), "Verdict: PASS_TO_USER fine\n"))

    def record(self, folder):
        return self.root / ".perun/decisions" / f"{folder.name}.md"

    def test_new_writes_packet_and_briefs_from_the_page(self):
        folder, out = self.new()
        self.assertEqual(out, [f"Read {folder}/brief-{r}.md and do what it says." for r in ROLES])
        self.assertEqual((self.root / ".perun/.gitignore").read_text(), "*\n")
        page, packet = PAGE.read_text(), (folder / "packet.md").read_text()
        self.assertEqual(len(re.findall(r"^## [1-7]\. ", packet, re.M)), 7)
        for comment in re.findall(r"<!-- (.*?) -->", packet):
            self.assertIn(comment, page)
        for role, own in zip(ROLES, ("**Chair** gives", "**Failure:**", "**Not undoable:**", "**Hidden cost:**", "reads the finished diff")):
            brief = (folder / f"brief-{role}.md").read_text()
            self.assertIn(own, brief)
            self.assertIn(f"{folder}/packet.md", brief)
            self.assertIn("At most 10 tool calls", brief)
            self.assertIn("no network", brief)
            self.assertNotRegex(brief, r"<(the council|packet|result file|separate copy|\d)")
            self.assertNotIn("own code,", brief)
        self.assertIn("reader: also the finished work", (folder / "brief-reader.md").read_text())

    def test_own_code_gets_more_calls_and_a_copy(self):
        folder, _ = self.new("--code")
        brief = (folder / "brief-failure.md").read_text()
        self.assertIn("At most 15 tool calls", brief)
        self.assertIn(f"{folder}/copy-failure:", brief)
        self.assertIn("never what deletes, sends or deploys", brief)

    def test_the_script_holds_no_sentence_of_the_page(self):
        source = SCRIPT.read_text()
        for line in PAGE.read_text().splitlines():
            for sentence in re.split(r"(?<=[.?:]) ", line.strip("-*| ")):
                if len(sentence) > 30:
                    self.assertNotIn(sentence, source)

    def test_bad_names_existing_folders_and_symlinks_write_nothing(self):
        for name in ("a/b", "..", "a b", "x" * 61, ""):
            self.assertEqual(run("new", name, "--root", str(self.root)).returncode, 2, name)
        self.assertFalse((self.root / ".perun").exists())
        self.new()
        self.assertEqual(run("new", "release-step", "--root", str(self.root)).returncode, 2)
        for link in (".perun", ".perun/rounds"):
            root, target = self.root / f"r{len(link)}", self.root / f"t{len(link)}"
            (root / link).parent.mkdir(parents=True)
            target.mkdir()
            (root / link).symlink_to(target)
            self.assertEqual(run("new", "n", "--root", str(root)).returncode, 2, link)
            self.assertEqual(list(target.iterdir()), [])

    def test_a_page_that_lacks_a_part_is_named_and_nothing_is_written(self):
        skill = self.root / "skill"
        (skill / "scripts").mkdir(parents=True)
        (skill / "references").mkdir()
        copy = Path(shutil.copy(SCRIPT, skill / "scripts"))
        for cut, missing in (("## Brief to paste", "Brief to paste"), ("## 4. ", "section 4")):
            (skill / "references/in-session.md").write_text(PAGE.read_text().replace(cut, "## gone "))
            r = run("new", "n", "--root", str(self.root), script=copy)
            self.assertEqual(r.returncode, 2, r.stderr)
            self.assertIn(missing, r.stderr)
            self.assertFalse((self.root / ".perun").exists())

    def test_close_writes_a_record_the_gate_accepts(self):
        folder, _ = self.new()
        self.fill(folder, council="- **Verdict:** REVISE say less\n", twin_not_undoable="PASS_TO_USER ok\n**HOLD** cannot be undone\n")
        r = run("close", str(folder))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.splitlines(), ["council: REVISE say less", "evil_twin: HOLD twin-not-undoable: cannot be undone"])
        text = self.record(folder).read_text()
        for part in ("question: ", "version: filled in", "- council: REVISE say less", "- twin-not-undoable: HOLD", str(folder)):
            self.assertIn(part, text)

        def gate():
            env = {**os.environ, "PERUN_DECISION_DIR": str(self.record(folder).parent), "PERUN_DECISION_GATE": ""}
            return subprocess.run([sys.executable, str(GATE)], input=json.dumps({"tool_name": "AskUserQuestion"}),
                                  capture_output=True, text=True, env=env).returncode

        self.assertEqual(gate(), 0)
        (folder / "council.md").write_text("PASS_TO_USER repaired\n")
        self.assertEqual(run("close", str(folder)).returncode, 0)
        self.assertIn("council: PASS_TO_USER repaired", self.record(folder).read_text())
        self.assertNotIn("say less", self.record(folder).read_text())
        self.record(folder).unlink()
        self.assertEqual(gate(), 2)

    def test_a_second_close_keeps_what_a_person_added_to_the_record(self):
        folder, _ = self.new()
        self.fill(folder)
        run("close", str(folder))
        with self.record(folder).open("a") as fh:
            fh.write("later fault: a dead link\n")
        self.assertIn("earlier record is kept", run("close", str(folder)).stderr)
        old, = self.record(folder).parent.glob("*.old")
        self.assertIn("later fault: a dead link", old.read_text())

    def test_a_round_never_reaches_git(self):
        def git(*args):
            return subprocess.run(["git", "-C", str(self.root), *args], capture_output=True, text=True, check=True).stdout
        git("init", "-q")
        (self.root / ".perun").mkdir()
        (self.root / ".perun/.gitignore").write_text("partial/\n")
        folder, _ = self.new()
        self.fill(folder)
        self.assertEqual(run("close", str(folder)).returncode, 0)
        git("add", "-A")
        self.assertEqual(git("ls-files").split(), [".perun/.gitignore"])

    def test_the_record_names_question_action_and_dates_and_the_rest_is_said(self):
        folder, _ = self.new()
        self.fill(folder, council="**C1: REVISE.** a wrong date\n> HOLD quoted\n")
        (folder / "twin-failure-2.md").write_text("HOLD\n")
        os.utime(folder / "council.md", (4e7, 4e7))
        r = run("close", str(folder))
        for part in ("not read: twin-failure-2.md", "not counted (quote or code) in council.md: > HOLD quoted"):
            self.assertIn(part, r.stderr)
        text = self.record(folder).read_text()
        for part in ("question: Ship it?", "- council: REVISE a wrong date [C1]", ", council 1971-"):
            self.assertIn(part, text)
        p = folder / "packet.md"
        p.write_text(p.read_text().replace("# Ship it?", "# <the question>"))
        self.assertIn("empty title", run("close", str(folder)).stderr)

    def test_an_incomplete_round_writes_no_record(self):
        folder, _ = self.new()
        self.assertIn("packet.md: empty point 1", run("close", str(folder)).stderr)
        self.fill(folder, twin_failure="> HOLD quoted\n```\nVerdict: HOLD\n```\nWe could hold.\n")
        r = run("close", str(folder))
        self.assertEqual((r.returncode, "twin-failure.md" in r.stderr), (1, True), r.stderr)
        self.fill(folder, council="PASS_TO_USER ok\n```\nHOLD behind an open block\n")
        self.assertEqual(run("close", str(folder)).returncode, 1)
        (folder / "council.md").unlink()
        self.assertIn("missing: council.md", run("close", str(folder)).stderr)
        self.assertFalse((self.root / ".perun/decisions").exists())

    def test_a_verdict_word_counts_wherever_it_stands(self):
        folder, _ = self.new()
        for text, want in (("Verdict: PASS_TO_USER\nAction 2: HOLD it removes the only copy\n| 3 | REVISE | wrong number |\n",
                            "HOLD it removes the only copy [Action 2]"),
                           ("PASS_TO_USER ok\n| 3 | REVISE | wrong number |\n", "REVISE wrong number [3]"),
                           ("PASS_TO_USER ok\nThere is no reason to HOLD this.\n", "HOLD this. [There is no reason to]"),
                           ("PASS_TO_USER ok\n```HOLD``` it\n", "HOLD it"),
                           ("PASS_TO_USER ok\n__HOLD__ it\n", "HOLD it"),
                           ("PASS_TO_USER ok\nHOLD, not REVISE and not PASS_TO_USER\n", "HOLD not REVISE and not PASS_TO_USER")):
            self.fill(folder, council=text)
            self.assertIn(f"council: {want}\n", run("close", str(folder)).stdout, text)

    def test_no_verdict_is_lost_in_a_row_a_filled_in_brief_line_or_small_letters(self):
        folder, _ = self.new()
        for text in ("| push | PASS_TO_USER | REVISE | HOLD |\n", "PASS_TO_USER | REVISE a wrong date | HOLD the only copy\n",
                     "Action 2: Hold, it is the only copy\n", "**Verdict for 2 - hold**\n"):
            self.fill(folder, council="Action 1: PASS_TO_USER ok\n" + text)
            self.assertIn("council: HOLD ", run("close", str(folder)).stdout, text)

    def test_a_pass_in_mid_sentence_stops_the_close(self):
        folder, _ = self.new()
        for text in ("Verdict: not PASS_TO_USER until a backup exists\n", "I cannot give PASS_TO_USER: no backup\n",
                     "Seen 2026-12-29 14.20, " * 9 + "so no PASS_TO_USER\n"):  # many dates in a line: slow patterns hang here
            self.fill(folder, council="Action 1: PASS_TO_USER ok\n" + text)
            r = run("close", str(folder))
            self.assertEqual((r.returncode, text.strip() in r.stderr), (1, True), r.stderr)
        self.assertFalse((self.root / ".perun/decisions").exists())
        for text in ("**A, B, C3: PASS_TO_USER.**", "- **296 PASS_TO_USER** fine", "| 3 | PASS_TO_USER | ok |", "Action 2 - PASS_TO_USER"):
            self.fill(folder, council=text + "\n")
            self.assertEqual(run("close", str(folder)).returncode, 0, text)

    def test_an_action_changed_after_every_verdict_stops_the_close(self):
        folder, _ = self.new()
        self.fill(folder)
        for seat in RESULTS:
            os.utime(folder / f"{seat}.md", (4e7, 4e7))
        r = run("close", str(folder))
        self.assertEqual((r.returncode, "changed after every verdict" in r.stderr), (1, True), r.stderr)
        (folder / "twin-failure.md").write_text("Verdict: PASS_TO_USER repair checked\n")
        self.assertEqual(run("close", str(folder)).returncode, 0)

    def test_the_brief_copied_into_a_result_is_no_verdict(self):
        folder, _ = self.new()
        brief = (folder / "brief-council.md").read_text()
        copied = [x for x in brief.splitlines() if x.startswith(("Verdict per action", "Use PASS_TO_USER"))]
        self.assertEqual(len(copied), 2)
        copied += [x for x in brief.splitlines() if "HOLD" in x and x not in copied]
        self.assertNotIn(copied[1], (folder / "brief-reader.md").read_text())
        self.fill(folder, council="\n".join(copied) + "\n> HOLD quoted\n")
        r = run("close", str(folder))
        self.assertEqual((r.returncode, "no verdict in council.md" in r.stderr), (1, True), r.stderr)

    def test_quoted_and_coded_words_do_not_count_beside_a_real_verdict(self):
        folder, _ = self.new()
        self.fill(folder, council="Verdict per action: PASS_TO_USER ok\n> Verdict: HOLD\n~~~\nHOLD\n~~~\n")
        self.assertIn("council: PASS_TO_USER ok", run("close", str(folder)).stdout)


if __name__ == "__main__":
    unittest.main()
