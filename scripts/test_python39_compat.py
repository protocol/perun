"""#2558: shipped skill scripts must run on the oldest interpreter in use (macOS stock python3 is 3.9).
Every git-tracked .claude/skills/**/*.py must parse with feature_version=(3, 9), call zip() with no strict=
keyword (3.10+), and not evaluate an `X | Y` annotation at runtime without `from __future__ import annotations`."""
import ast
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def problems(path, src):
    """List of 'file:line: message' for one source text."""
    try:
        tree = ast.parse(src, filename=str(path), feature_version=(3, 9))
    except SyntaxError as e:
        return [f"{path}:{e.lineno}: does not parse as Python 3.9 ({e.msg})"]
    out = []
    lazy = any(isinstance(n, ast.ImportFrom) and n.module == "__future__" and any(a.name == "annotations" for a in n.names)
               for n in tree.body)

    def union(a):
        return a is not None and any(isinstance(n, ast.BinOp) and isinstance(n.op, ast.BitOr) for n in ast.walk(a))

    for n in ast.walk(tree):
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "zip" and any(k.arg == "strict" for k in n.keywords):
            out.append(f"{path}:{n.lineno}: zip(strict=) needs Python 3.10")
        if lazy:
            continue
        anns = []
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
            a = n.args
            anns = [x.annotation for x in a.posonlyargs + a.args + a.kwonlyargs + [a.vararg, a.kwarg] if x] + [n.returns]
        elif isinstance(n, ast.AnnAssign) and n in tree.body + [m for c in tree.body if isinstance(c, ast.ClassDef) for m in c.body]:
            anns = [n.annotation]
        if any(union(x) for x in anns):
            out.append(f"{path}:{n.lineno}: `X | Y` annotation needs Python 3.10 (add `from __future__ import annotations`)")
    return out


class Compat(unittest.TestCase):
    def check(self, src):
        with tempfile.TemporaryDirectory() as t:
            return problems(Path(t) / "x.py", src)

    def test_red_cases(self):
        self.assertTrue(self.check("match 1:\n    case 1: pass\n"))
        self.assertTrue(self.check("z = zip(a, b, strict=True)\n"))
        self.assertTrue(self.check("def f(x: int | None): pass\n"))
        self.assertTrue(self.check("def f() -> int | None: pass\n"))
        self.assertTrue(self.check("x: int | None = None\n"))

    def test_clean_cases(self):
        self.assertEqual(self.check("from __future__ import annotations\ndef f(x: int | None): pass\n"), [])
        self.assertEqual(self.check("z = zip(a, b)\ndef f(x: 'int | None'): pass\n"), [])

    def test_shipped_scripts(self):
        files = subprocess.run(["git", "ls-files", "-z", ".claude/skills"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.split("\0")
        bad = []
        for f in filter(lambda f: f.endswith(".py"), files):
            bad += problems(f, (ROOT / f).read_text(encoding="utf-8"))
        self.assertEqual(bad, [], "\n".join(bad))


if __name__ == "__main__":
    unittest.main()
