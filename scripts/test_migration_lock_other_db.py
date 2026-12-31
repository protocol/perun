#!/usr/bin/env python3
"""migration_lock_map.py leaves out migration files under MySQL and SQLite folders and says how many. Fictional SQL only."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / ".claude/skills/deep-code-review/scripts/migration_lock_map.py"
BASE = "CREATE TABLE orders (id int);\n"
INDEX = "CREATE INDEX o ON orders (id);\n"


def scan(folders, top="p"):
    with tempfile.TemporaryDirectory() as t:
        for d in folders:
            p = Path(t, top, d)
            p.mkdir(parents=True, exist_ok=True)
            (p / "001.sql").write_text(BASE)
            (p / "002.sql").write_text(INDEX)
        r = subprocess.run(["python3", "-I", str(SCRIPT), str(Path(t, top))], capture_output=True, text=True, check=True)
        return sorted(x.split("\t")[0].split(top + "/")[-1] for x in r.stdout.splitlines()), r.stderr


class OtherDatabaseFolders(unittest.TestCase):
    def test_left_out_and_counted(self):
        rows, err = scan(["migrations/postgres", "migrations/mysql", "db/MariaDB/migrations", "migrations/sqlite", "migrations/SQLite3"])
        self.assertEqual(rows, ["db/MariaDB", "migrations/SQLite3", "migrations/mysql", "migrations/postgres/002.sql", "migrations/sqlite"])  # one row per folder that carries the name
        self.assertIn("2 files, 1 leads, 8 files left out", err)

    def test_every_file_left_out(self):
        rows, err = scan(["migrations/mysql"])
        self.assertEqual(rows, ["migrations/mysql"])  # two files, one folder
        self.assertIn("0 files, 0 leads, 2 files left out", err)
        self.assertNotIn("no migration files", err)

    def test_the_row_does_not_hold_the_repeat_audit(self):
        with tempfile.TemporaryDirectory() as t:
            p = Path(t, "db/mysql/migrations")
            p.mkdir(parents=True)
            (p / "001.sql").write_text(BASE)
            out = subprocess.run(["python3", "-I", str(SCRIPT), t], capture_output=True, text=True, check=True).stdout
        f, _, rule, msg = out.rstrip("\n").split("\t")
        self.assertEqual((f, rule), ("db/mysql", "not-checked"))
        sys.path.insert(0, str(SCRIPT.parent))
        import audit_sweep
        self.assertTrue(audit_sweep.env_gap({"tool": "migration-lock", "rule": rule, "file": f, "message": msg}))

    def test_still_reported(self):
        for d in ("migrations", "mysql_import/migrations"):
            self.assertEqual(scan([d])[0], [d + "/002.sql"])

    def test_project_folder_name_does_not_count(self):
        rows, err = scan(["migrations"], top="mysql")
        self.assertEqual(rows, ["migrations/002.sql"])
        self.assertNotIn("left out", err)


if __name__ == "__main__":
    unittest.main()
