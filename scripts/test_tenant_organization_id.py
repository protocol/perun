#!/usr/bin/env python3
"""Tests: tenant_scope_check.py gives a model with organizationId one row that lists every call to check."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / ".claude/skills/deep-code-review/scripts/tenant_scope_check.py"
SCHEMA = """model Team {
  id String @id
}
model Invoice {
  id String @id
  organizationId String
  team Team @relation(fields: [teamId], references: [id])
}
model Note {
  id String @id
  team Team @relation(fields: [teamId], references: [id])
}
model Doc {
  id String @id
  teamId String
}
"""
ONE = """await db.invoice.findUnique({ where: { id } });
await db.note.findUnique({ where: { id } });
await db.note.delete({ where: { id } });
await db.doc.delete({ where: { id } });
"""
TWO = """await db.invoice.update({ where: { id }, data });
await db.invoice.delete({ where: { id } });
"""


class OrganizationId(unittest.TestCase):
    def test_rows(self):
        with tempfile.TemporaryDirectory() as tmp:
            for name, text in (("schema.prisma", SCHEMA), ("app/api/a/route.ts", ONE), ("app/api/b/route.ts", TWO)):
                p = Path(tmp) / name
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(text)
            out = subprocess.run([sys.executable, str(SCRIPT), tmp], capture_output=True, text=True, check=True).stdout
        self.assertEqual([x for x in out.splitlines() if "Invoice" in x and x.startswith("app/")], [
            "app/api/a/route.ts:1: MED: model missing tenant key: Invoice has organizationId; check that these calls filter "
            "by it (3 calls in 2 files): app/api/a/route.ts:1; app/api/b/route.ts:1,2"])
        self.assertIn("app/api/a/route.ts:2: MED: model missing tenant key: Note links to a tenant model but has none of "
                      "workspaceId/orgId/tenantId/teamId; scope via a parent relation if present", out)
        self.assertEqual(sum(x.startswith("app/") and "Note links" in x for x in out.splitlines()), 1)
        self.assertIn("app/api/a/route.ts:4: HIGH: unscoped", out)


if __name__ == "__main__":
    unittest.main()
