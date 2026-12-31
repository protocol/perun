#!/usr/bin/env python3
"""line_leads `absent-passes`: an order assertion that also passes when the earlier text is missing."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / ".claude/skills/deep-code-review/scripts"))
import line_leads  # noqa: E402


def rows(path, text):
    """Line numbers of the `absent-passes` leads for one file."""
    return [number for number, rule, _ in line_leads.scan(path, text) if rule == "absent-passes"]


# Planted faults: nothing in the test shows that the earlier text is there.
for path, line in (
    ("a.test.ts", 'expect(body.indexOf("a")).toBeLessThan(body.indexOf("b"));'),
    ("a.test.ts", 'expect(body.indexOf("b")).toBeGreaterThan(body.indexOf("a"));'),
    ("a.test.js", "assert.ok(s.indexOf(A) < s.indexOf(B));"),
    ("test_a.py", 'assert s.find("a") < s.find("b")'),
    ("test_a.py", 'self.assertLess(s.find("a"), s.find("b"))'),
):
    assert rows(path, line) == [1], (path, line)

# Controls that must stay silent.
ORDER = 'expect(body.indexOf("a")).toBeLessThan(body.indexOf("b"));'
for proof in (
    'expect(body).toContain("a");',
    'expect(body.indexOf("a")).toBeGreaterThan(-1);',
    'assert.ok(body.indexOf("a") >= 0);',
    "assert.match(body, /xay/);",
):
    assert rows("a.test.ts", proof + "\n" + ORDER) == [], proof
assert rows("test_a.py", 'assert "a" in s\nassert s.find("a") < s.find("b")') == []
assert rows("test_a.py", 'assert -1 < s.find("a") < s.find("b")') == []
assert rows("test_a.py", 'assert s.index("a") < s.index("b")') == []  # index raises on a missing text
assert rows("src/app.ts", 'if (s.indexOf("a") < s.indexOf("b")) swap();') == []  # not a test
chain = 'expect(s).toContain("a");\nexpect(s.indexOf("a")).toBeLessThan(s.indexOf("b"));\nexpect(s.indexOf("b")).toBeLessThan(s.indexOf("c"));'
assert rows("a.test.ts", chain) == []

# A proof in another test, or a "does not contain", proves nothing.
assert rows("a.test.ts", 'it("x", () => {\n  expect(body).toContain("a");\n});\nit("y", () => {\n  ' + ORDER + "\n});") == [5]
assert rows("a.test.ts", 'expect(body).not.toContain("a");\n' + ORDER) == [2]
print("OK")
