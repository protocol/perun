#!/usr/bin/env python3
"""route_auth_map.py: a folder named e2e-tests holds tests only at the top of the scanned folder. Fictional code only."""
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / ".claude/skills/deep-code-review/scripts/route_auth_map.py"
OPEN = "export async function POST(req) {\n  return db.item.delete();\n}\n"


class E2eFolders(unittest.TestCase):
    def test_only_a_folder_at_the_top(self):
        with tempfile.TemporaryDirectory() as t:
            for n in ("e2e-tests/app/api/a", "web/e2e_test/app/api/b", "app/api/e2e-tests", "src/routes/e2e_tests/app/api/c"):
                Path(t, n).mkdir(parents=True)
                Path(t, n, "route.ts").write_text(OPEN)
            out = subprocess.run(["python3", "-I", str(SCRIPT), t], capture_output=True, text=True, check=True).stdout
        self.assertEqual(sorted(x.split(":")[0] for x in out.splitlines() if ": HIGH: " in x), ["app/api/e2e-tests/route.ts", "src/routes/e2e_tests/app/api/c/route.ts", "web/e2e_test/app/api/b/route.ts"])


if __name__ == "__main__":
    unittest.main()
