#!/usr/bin/env python3
"""README front-door checks: the first install command is near the top, the top section passes comms_lint's readme
kind, every `## ` section fits the readme kind's word and line ceilings (read from comms_lint, not hard-coded), every
relative link (and #anchor into a markdown file) resolves, and the update recipe heading and link stay as
scripts/perun_doctor.py cites them. Each check is a function over README text, and a planted bad README must fail each.
Reads files only; offline."""
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / ".claude/skills/communication-structure/scripts"))
import comms_lint as L  # noqa: E402

FIRST_INSTALL_BY = 30
INSTALL = re.compile(r"^(/plugin install |codex plugin|gemini extensions install|copilot plugin)|`[^`\n]*install\.sh [^`\n]+`")
LINK = re.compile(r"\]\(([^)\s]+)\)")


def first_install_line(text):
    return next((i for i, ln in enumerate(text.splitlines(), 1) if INSTALL.search(ln)), None)


def split_sections(text):
    """(top, [section]) where top is everything before the first `## ` heading."""
    parts = re.split(r"(?m)^(?=## )", text)
    return parts[0], parts[1:]


def check_install_early(text):
    n = first_install_line(text)
    return [] if n and n <= FIRST_INSTALL_BY else [f"first install command at line {n}, want <= {FIRST_INSTALL_BY}"]


def check_top(text):
    r = L.lint("readme", split_sections(text)[0])
    return [] if r["ok"] else [f"top section below the readme bar: {r['score']}"]


def check_sections(text):
    max_words, max_lines, _ = L.load_kinds()["readme"]
    out = []
    for s in split_sections(text)[1]:
        r = L.lint("readme", s)
        if r["words"] > max_words or r["lines"] > max_lines:
            out.append(f"{s.splitlines()[0]}: {r['words']} words / {r['lines']} lines over {max_words} / {max_lines}")
    return out


def slug(h):
    return re.sub(r"\s", "-", re.sub(r"[^\w\s-]", "", h.strip().lower()))


def anchors(md):
    heads = re.findall(r"(?m)^#{1,6}\s+(.+?)\s*$", md)
    return {slug(h) for h in heads} | set(re.findall(r'<a id="([^"]+)"', md))


def check_links(text, base=ROOT):
    out = []
    for target in LINK.findall(text):
        if re.match(r"[a-z][a-z0-9+.-]*:", target):
            continue
        path, _, frag = target.partition("#")
        f = base / path if path else base / "README.md"
        if path and not f.exists():
            out.append(f"missing: {target}")
        elif frag and f.suffix == ".md" and f.is_file():
            src = text if not path else f.read_text(encoding="utf-8")
            if frag not in anchors(src):
                out.append(f"no anchor: {target}")
    return out


def check_update(text):
    ok = "\n## Update Perun\n" in text and "(docs/getting-started.md#update-now)" in text
    return [] if ok else ["`## Update Perun` heading or its docs/getting-started.md#update-now link is gone"]


def check_doc_anchors(text, docs=None):
    """Every `README.md#<anchor>` link in docs/*.md must resolve to a README heading."""
    docs = docs if docs is not None else {f.name: f.read_text(encoding="utf-8") for f in (ROOT / "docs").glob("*.md")}
    have = anchors(text)
    return [f"{n}: no README anchor #{a}" for n, d in docs.items()
            for a in re.findall(r"README\.md#([^)\s]+)", d) if a not in have]


GENERATED = {"scoreboard.md"}  # header says generated: exempt from the opener check
OPENER_MAX = 50
NOT_PROSE = re.compile(r"^(\||<|```|~~~|#|>|!\[|\[!\[|[-*+] |\d+\. |-{3,}\s*$|\*{3,}\s*$|    |\t)")


def check_opener(name, md):
    """A README-linked doc opens, right after its H1, with a 1..OPENER_MAX word prose paragraph (no table, HTML, code or list first)."""
    lines = md.splitlines()
    i = next((k for k, ln in enumerate(lines) if ln.startswith("# ")), None)
    if i is None:
        return [f"{name}: no H1"]
    rest = lines[i + 1:]
    while rest and not rest[0].strip():
        rest.pop(0)
    if not rest or NOT_PROSE.match(rest[0]):
        return [f"{name}: first block after the H1 is not a prose paragraph"]
    para = []
    for ln in rest:
        if not ln.strip():
            break
        para.append(ln)
    if any(NOT_PROSE.match(ln) for ln in para):
        return [f"{name}: opener paragraph has a non-prose line (table, HTML, code, list, quote, image or rule)"]
    n = len(" ".join(para).split())
    return [] if n <= OPENER_MAX else [f"{name}: opener is {n} words, want <= {OPENER_MAX}"]


def check_openers(text, docs=None):
    """check_opener over every docs/*.md the README links, generated ones exempt."""
    names = sorted(set(re.findall(r"\(docs/([\w-]+\.md)[)#]", text)) - GENERATED)
    docs = docs if docs is not None else {n: (ROOT / "docs" / n).read_text(encoding="utf-8") for n in names}
    return [p for n in names for p in check_opener(n, docs[n])]


CHECKS = (check_install_early, check_top, check_sections, check_links, check_update, check_openers)


class ReadmeFrontDoor(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = (ROOT / "README.md").read_text(encoding="utf-8")

    def test_readme_passes_every_check(self):
        for c in CHECKS:
            self.assertEqual(c(self.text), [], c.__name__)

    def test_planted_bad_readmes_fail_each_check(self):
        pad = "\n".join(f"Filler line {i}." for i in range(40))
        top, rest = self.text.split("\n## ", 1)
        words = " ".join(["word"] * 400)
        prose_only = "The installer is install.sh, see below.\n" + pad + "\n/plugin install x@y\n"
        bad = {
            check_install_early: top.replace("\n```", "\n" + pad + "\n```", 1) + "\n## " + rest,
            check_top: "I hope this helps. " + words + "\n\n## " + rest,
            check_sections: self.text.replace("\n## Safety\n", "\n## Safety\n\n" + words + "\n", 1),
            check_links: self.text + "\n[x](docs/no-such-file.md) [y](docs/getting-started.md#no-such-heading)\n",
            check_update: self.text.replace("## Update Perun", "## Updating"),
            check_openers: self.text,
        }
        self.assertTrue(check_install_early(prose_only))
        self.assertEqual(check_doc_anchors(self.text), [])
        self.assertTrue(check_doc_anchors(self.text, {"x.md": "[a](../README.md#start-in-60-seconds)"}))
        self.assertEqual(check_install_early("Intro `install.sh` is a script.\n" + pad + "\n/plugin install x@y\n"), ["first install command at line 42, want <= 30"])
        self.assertEqual(set(bad), set(CHECKS))
        names = sorted(set(re.findall(r"\(docs/([\w-]+\.md)[)#]", self.text)) - GENERATED)
        ok = {n: "# T\n\nShort opener.\n" for n in names}
        self.assertEqual(check_openers(self.text, ok), [])
        long = {**ok, names[0]: "# T\n\n" + words + "\n"}
        table = {**ok, names[0]: "# T\n\n| a | b |\n|---|---|\n| 1 | 2 |\n\nShort opener.\n"}
        planted = ["> quoted\n\nShort opener.", "![x](a.png)\n\nShort opener.", "- item\n\nShort opener.", "---\n\nShort opener.",
                   "    indented code\n\nShort opener.", "~~~\ncode\n~~~", "Short opener.\n| a | b |\n|---|---|"]
        for body in planted:
            self.assertTrue(check_openers(self.text, {**ok, names[0]: "# T\n\n" + body + "\n"}), body)
        for check, text in bad.items():
            if check is check_openers:
                self.assertTrue(check(self.text, long) and check(self.text, table), check.__name__)
            else:
                self.assertTrue(check(text), check.__name__)

    def test_link_checker_flags_each_kind(self):
        self.assertEqual(len(check_links("[a](docs/nope.md) [b](docs/getting-started.md#nope)")), 2)
        self.assertEqual(check_links("[a](#x)\n## X\n"), [])


if __name__ == "__main__":
    unittest.main()
