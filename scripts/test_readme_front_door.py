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


CHECKS = (check_install_early, check_top, check_sections, check_links, check_update)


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
        }
        self.assertTrue(check_install_early(prose_only))
        self.assertEqual(check_doc_anchors(self.text), [])
        self.assertTrue(check_doc_anchors(self.text, {"x.md": "[a](../README.md#start-in-60-seconds)"}))
        self.assertEqual(check_install_early("Intro `install.sh` is a script.\n" + pad + "\n/plugin install x@y\n"), ["first install command at line 42, want <= 30"])
        self.assertEqual(set(bad), set(CHECKS))
        for check, text in bad.items():
            self.assertTrue(check(text), check.__name__)

    def test_link_checker_flags_each_kind(self):
        self.assertEqual(len(check_links("[a](docs/nope.md) [b](docs/getting-started.md#nope)")), 2)
        self.assertEqual(check_links("[a](#x)\n## X\n"), [])


if __name__ == "__main__":
    unittest.main()
