# Registers scripts/test_migration_lock_map.py with CI (see the "Per-PR tests" step in ci.yml).
python3 scripts/test_migration_lock_map.py
python3 scripts/test_migration_lock_other_db.py
