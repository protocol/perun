#!/usr/bin/env python3
"""line_leads `in-allow-list`: `in` on an object literal used as an allow list."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / ".claude/skills/deep-code-review/scripts"))
import line_leads  # noqa: E402


def rows(path, text):
    """Line numbers of the `in-allow-list` leads for one file."""
    return [number for number, rule, _ in line_leads.scan(path, text) if rule == "in-allow-list"]


# Planted faults.
for path, text, line in [('api/route.ts', 'if (!(impact in IMPACTS)) return bad();', 1), ('ui/code.ts', 'return code in NAMES ? code : null;', 1), ('api/route.js', 'if (phase && phase in PRESETS) {', 1)]:
    assert rows(path, text) == [line], (path, text, rows(path, text))
# Safe twins stay silent.
for path, text in [('api/route.ts', 'if (!Object.hasOwn(IMPACTS, impact)) return bad();'), ('api/route.ts', 'for (const key in IMPACTS) {'), ('api/route.ts', 'type Labels = { [key in LEVELS]: string };'), ('api/route.ts', 'const rest = all.filter((t) => !(t in DONE));'), ('api/route.ts', 'if ("id" in record) return;'), ('api/route.py', 'if (impact in IMPACTS):')]:
    assert rows(path, text) == [], (path, text)
print("OK")
