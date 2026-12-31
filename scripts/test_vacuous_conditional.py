#!/usr/bin/env python3
"""Regression: the static pass reports a test whose every assertion stands behind a condition or a maybe-empty loop."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                ".claude", "skills", "agentic-delivery", "scripts"))
import vacuous_test_gate as g  # noqa: E402

WHY = "behind a condition"


def py(body, top=""):
    return any(WHY in m for _, m in g.py_static(f"{top}\ndef test_a(self):\n" + "".join(f"    {l}\n" for l in body.split("\n"))))


def js(body, top=""):
    return any(WHY in m for _, m in g.js_static(f"{top}\nit('a', () => {{\n  const x = load();\n  {body}\n}});\n"))


class Python(unittest.TestCase):
    def test_reported(self):
        for body in ("x = load()\nif x:\n    assert x.ok",
                     "x = load()\nif x:\n    assert x.ok\nelse:\n    print(x)",
                     "x = load()\nif x:\n    if x.y:\n        assert x.ok\nelse:\n    assert not x",
                     "for row in ROOT.glob('*'):\n    assert row",
                     "rows = re.findall('a', load())\nfor i, row in enumerate(rows):\n    self.assertTrue(row)"):
            self.assertTrue(py(body), body)

    def test_not_reported(self):
        for body in ("x = load()\nif x:\n    assert x.ok\nelse:\n    assert not x",
                     "x = load()\nif x:\n    assert x.ok\nelse:\n    raise AssertionError",
                     "x = load()\nif not x:\n    pytest.skip('none')\nelse:\n    assert x",
                     "x = load()\nif x:\n    assert x.ok\nassert x is not None",
                     "x = load()\nassert x\nfor row in x:\n    assert row",
                     "for n in ['a', *ROOT.glob('*')]:\n    assert f(n)",
                     "for n in (1, 2):\n    assert f(n)",
                     "for n in mod.CASES:\n    if n:\n        assert f(n)",
                     "with self.subTest():\n    assert f()"):
            self.assertFalse(py(body), body)


class JavaScript(unittest.TestCase):
    def test_reported(self):
        for body in ("if (x) expect(x).toBe(1);",
                     "if (x) {\n    expect(x).toBe(1);\n  }",
                     "if (x) {\n    expect(x).toBe(1);\n  } else {\n    log(x);\n  }",
                     "for (const r of x.match(/a/g)) {\n    expect(r).toBe(1);\n  }",
                     "readdirSync(x).forEach((r) => expect(r).toBe(1));"):
            self.assertTrue(js(body), body)

    def test_not_reported(self):
        for body in ("if (x) {\n    expect(x).toBe(1);\n  } else {\n    expect(x).toBeNull();\n  }",
                     "if (x) expect(x).toBe(1);\n  else throw new Error('no x');",
                     "if (x) expect(x).toBe(1);\n  expect(x).toBeDefined();",
                     "expect.assertions(1);\n  if (x) expect(x).toBe(1);",
                     "expect(x.length).toBeGreaterThan(0);\n  for (const r of x.match(/a/g)) expect(r).toBe(1);",
                     "for (const n of CASES) if (n) expect(f(n)).toBe(n);",
                     "[1, 2].forEach((n) => { if (n) expect(f(n)).toBe(n); });",
                     "if (!x) { return; } expect(x).toBe(1);",
                     "for (const t of ['reading', 'wide']) {\n    expect(x).toBe(t);\n  }",
                     "for (const t of CASES) if (t) log(/[{,]/.test(t));\n  expect(x).toBe(1);"):
            self.assertFalse(js(body, "const reading = x.match(/r/);"), body)


if __name__ == "__main__":
    unittest.main()
