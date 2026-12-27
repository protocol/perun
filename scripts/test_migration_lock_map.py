#!/usr/bin/env python3
"""migration_lock_map.py: positives exact, decoys that must stay silent, and the review_checks.sh --full row. Fictional SQL only."""
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

S = Path(__file__).resolve().parent.parent / ".claude/skills/deep-code-review/scripts"
ENV = dict(os.environ, PATH="/usr/bin:/bin:" + os.environ.get("PATH", ""))
M = "db/migrations/"
BASE = "CREATE TABLE orders (id int PRIMARY KEY, status text, user_id int);\nCREATE TABLE users (id int PRIMARY KEY);\n"
POS = {
    M + "002_a.sql": (
        "-- add things\nALTER TABLE orders ADD CONSTRAINT o_status CHECK (status IN ('a','b'));\n"
        "ALTER TABLE public.orders ADD CONSTRAINT o_user FOREIGN KEY (user_id) REFERENCES users (id);\n"
        "ALTER TABLE \"orders\" ALTER COLUMN status SET NOT NULL;\nALTER TABLE orders ALTER COLUMN status TYPE varchar(20);\n",
        {(2, "sql-constraint-validating"), (3, "sql-constraint-validating"), (4, "sql-set-not-null"), (5, "sql-alter-column-type")}),
    M + "003_idx.sql": ("CREATE INDEX orders_user_idx ON orders (user_id);\n", {(1, "sql-index-not-concurrent")}),
    M + "006_multi.sql": ("CREATE INDEX o_a ON orders (status);\nCREATE INDEX o_b ON orders (user_id);\n", {(1, "sql-index-not-concurrent")}),
}
DECOYS = {
    M + "004_ok.sql": "ALTER TABLE orders ADD CONSTRAINT o_ok CHECK (id > 0) NOT VALID;\nCREATE INDEX CONCURRENTLY IF NOT EXISTS i2 ON orders (status);\n",
    M + "005_new.sql": "CREATE TABLE fresh (id int);\nCREATE INDEX fresh_idx ON fresh (id);\nALTER TABLE fresh ADD CONSTRAINT f CHECK (id > 0);\nALTER TABLE fresh ALTER COLUMN id SET NOT NULL;\n",
    M + "007_timeout.sql": "SET LOCAL lock_timeout = '5s';\nALTER TABLE orders ADD CONSTRAINT o_t CHECK (id > 0);\n",
    M + "008_unknown.sql": "ALTER TABLE elsewhere ADD CONSTRAINT e CHECK (id > 0);\n-- ALTER TABLE orders ALTER COLUMN status SET NOT NULL;\n",
    M + "009_down.down.sql": "ALTER TABLE orders ADD CONSTRAINT d CHECK (id > 0);\n",
    "sql/install.sql": "ALTER TABLE orders ADD CONSTRAINT i CHECK (id > 0);\n",
}


def scan(files):
    with tempfile.TemporaryDirectory() as t:
        for n, s in files.items():
            p = Path(t, n)
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(s)
        r = subprocess.run(["python3", "-I", str(S / "migration_lock_map.py"), t], capture_output=True, text=True, env=ENV)
        return {tuple(x.split("\t")[:3]) for x in r.stdout.splitlines()}, r.stderr


class MigrationLockMap(unittest.TestCase):
    def test_positives_exact(self):
        got, _ = scan({M + "001_base.sql": BASE, **{n: s for n, (s, _) in POS.items()}})
        self.assertEqual(got, {(n, str(l), r) for n, (_, e) in POS.items() for l, r in e})

    def test_decoys_silent(self):
        got, err = scan({M + "001_base.sql": BASE, **DECOYS})
        self.assertEqual(got, set())
        self.assertIn("0 leads", err)

    def test_no_migrations(self):
        self.assertIn("no migration files", scan({"a.sql": "select 1;"})[1])

    def test_review_checks_full_row(self):
        with tempfile.TemporaryDirectory() as t:
            Path(t, "migrations").mkdir()
            Path(t, "migrations/001.sql").write_text(BASE)
            Path(t, "migrations/002.sql").write_text(POS[M + "003_idx.sql"][0])
            for a in (["init", "-q"], ["add", "."], ["-c", "user.email=a@example.com", "-c", "user.name=Acme", "commit", "-qm", "f"]):
                subprocess.run(["git", "-C", t, *a], check=True, capture_output=True, env=ENV)
            r = subprocess.run(["bash", str(S / "review_checks.sh"), "--full", "--repo", t], capture_output=True, text=True, env=dict(ENV, PATH="/usr/bin:/bin"))
        rows = [x for x in json.loads(r.stdout) if x["tool"] == "migration-lock"]
        self.assertEqual([(x["file"], x["line"], x["rule"]) for x in rows], [("migrations/002.sql", 1, "sql-index-not-concurrent")])


if __name__ == "__main__":
    unittest.main()
