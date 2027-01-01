#!/usr/bin/env python3
"""moved_code.py: a change that only moves Python code is proven (exit 0); anything else is named and never exits 0."""
import os
import subprocess
import sys
import tempfile
import unittest

SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".claude", "skills", "deep-code-review", "scripts", "moved_code.py")
F = "@dec\ndef f(a, b=1):\n    return a + b\n"
G = "class G:\n    def m(self):\n        return 2\n"
BASE = {"a.py": "import os\n\n" + F + "\n\n" + G}


def run(head, base=BASE):
    with tempfile.TemporaryDirectory() as d:
        env = dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")

        def git(*a):
            subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *a], cwd=d, env=env, check=True, capture_output=True)

        git("init", "-q")
        old = set()
        for files in (base, head):
            for p in old - set(files):
                os.remove(os.path.join(d, p))
            for p, body in files.items():
                with open(os.path.join(d, p), "w") as fh:
                    fh.write(body)
            old = set(files)
            git("add", "-A")
            git("commit", "-q", "--allow-empty", "-m", "c")
        r = subprocess.run([sys.executable, SCRIPT, "HEAD~1", "HEAD"], cwd=d, env=env, capture_output=True, text=True)
        return r.returncode, r.stdout + r.stderr


class MovedCode(unittest.TestCase):
    def test_pure_move_with_new_comments_and_blank_lines(self):
        code, out = run({"a.py": "import os\nfrom b import G\n\n" + F, "b.py": "# moved here\n\n\n" + G.replace("return 2", "return 2  # two")})
        self.assertEqual(code, 0, out)
        self.assertIn("moved unchanged: G (a.py -> b.py)", out)

    def test_changed_default_and_decorator_are_named(self):
        for edit in (("b=1", "b=2"), ("@dec", "@other")):
            code, out = run({"a.py": "import os\n\n" + G, "b.py": F.replace(*edit)})
            self.assertEqual(code, 1, out)
            self.assertIn("changed: f (a.py -> b.py)", out)

    def test_removed_and_added(self):
        code, out = run({"a.py": "import os\n\n" + F + "\ndef h():\n    pass\n"})
        self.assertEqual(code, 1, out)
        self.assertIn("removed: G (a.py)", out)
        self.assertIn("added: h (a.py)", out)

    def test_changed_module_value_is_not_a_move(self):
        code, out = run({"a.py": "LIMIT = 500\n" + F}, {"a.py": "LIMIT = 5\n" + F})
        self.assertEqual(code, 1, out)
        self.assertIn("other top-level code", out)

    def test_other_language_is_not_checked(self):
        code, out = run({"a.js": "let x = 2\n"}, {"a.js": "let x = 1\n"})
        self.assertEqual(code, 3, out)
        self.assertIn("not checked: a.js", out)
        self.assertNotIn("unchanged", out)

    def test_docs_beside_a_move_stay_silent(self):
        code, out = run({"b.py": BASE["a.py"], "NOTES.md": "moved\n"})
        self.assertEqual(code, 0, out)
        self.assertNotIn("not checked: NOTES.md", out)

    def test_unparsable_and_unknown_commit_fail(self):
        self.assertEqual(run({"a.py": "def (:\n"})[0], 2)
        self.assertEqual(subprocess.run([sys.executable, SCRIPT, "--nope", "HEAD"], capture_output=True).returncode, 2)


if __name__ == "__main__":
    unittest.main()
