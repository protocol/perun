"""Every skill's SKILL.md and reference file has an even number of code fences.

An unclosed fence turns the rest of the file into one code block, so headings and templates after it are
read as literal text. Known limit: counts fence lines only, so two unclosed fences in one file cancel out.
"""
import pathlib
import unittest

SKILLS = pathlib.Path(__file__).resolve().parent.parent / ".claude/skills"


class Fences(unittest.TestCase):
    def test_fence_count_is_even(self):
        files = sorted([*SKILLS.glob("*/SKILL.md"), *SKILLS.glob("*/references/*.md")])
        self.assertTrue(files)
        odd = [str(f.relative_to(SKILLS)) for f in files
               if sum(x.lstrip().startswith("```") for x in f.read_text(encoding="utf-8").split("\n")) % 2]
        self.assertEqual(odd, [])


if __name__ == "__main__":
    unittest.main()
