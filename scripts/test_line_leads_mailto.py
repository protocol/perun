#!/usr/bin/env python3
"""line_leads `mailto-unencoded`: a value put into a mailto: link without encoding."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / ".claude/skills/deep-code-review/scripts"))
import line_leads  # noqa: E402


def rows(path, text):
    """Line numbers of the `mailto-unencoded` leads for one file."""
    return [number for number, rule, _ in line_leads.scan(path, text) if rule == "mailto-unencoded"]


# Planted faults.
for path, text, line in [('ui/Card.tsx', '<a href={`mailto:${person.email}`}>write</a>', 1), ('ui/card.js', 'link.href = "mailto:" + email;', 1), ('web/page.py', 'href = f"mailto:{row.email}"', 1)]:
    assert rows(path, text) == [line], (path, text, rows(path, text))
# Safe twins stay silent.
for path, text in [('ui/Card.tsx', '<a href={`mailto:${encodeURIComponent(person.email)}`}>write</a>'), ('ui/Card.tsx', '<a href={`mailto:${SUPPORT}`}>write</a>'), ('ui/Card.tsx', '<a href={`mailto:${supportEmail}`}>write</a>'), ('ui/Card.tsx', '<a href="mailto:hello@example.com">write</a>'), ('api/agent.ts', 'const ua = `reader (mailto:${this.contact})`;'), ('ui/CardMock.tsx', '<a href={`mailto:${email}`}>write</a>')]:
    assert rows(path, text) == [], (path, text)
print("OK")
