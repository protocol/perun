#!/usr/bin/env python3
"""migration_lock_map.py DIR -- deterministic lead-finder for Postgres migration statements that lock or rewrite a table an EARLIER migration created. Report-only, stdlib only.

Usage: python3 -I migration_lock_map.py DIR

Read this when you review SQL migrations: a plain index build, a validating constraint, SET NOT NULL or a column type change holds a lock that blocks writes (or all access) while it scans or rewrites a table that already holds data.
Rows are `file<TAB>line<TAB>rule<TAB>message`; stderr gets one summary line. Rules, each on a table created by an earlier migration file (files sorted by path; a table created in the SAME file is empty and never reported):
- `sql-index-not-concurrent`: `CREATE [UNIQUE] INDEX` without `CONCURRENTLY` (reported only when it is the file's one statement and the file opens no `BEGIN`: `CONCURRENTLY` cannot run inside a transaction, which a multi-statement file or a transactional runner supplies);
- `sql-constraint-validating`: `ADD [CONSTRAINT n] FOREIGN KEY|CHECK` without `NOT VALID`;
- `sql-set-not-null`: `ALTER COLUMN c SET NOT NULL`;
- `sql-alter-column-type`: `ALTER COLUMN c [SET DATA] TYPE`.
Only `.sql` files whose path contains `migrat` are read; `down`/`rollback`/`revert` files are skipped. A file that sets `lock_timeout` is skipped (the lock wait is already bounded by design). A row is a lead, never a finding: a small table makes the lock brief, and a runner that cannot split a file may make the fix a larger change. SILENCE IS NOT PROOF of a safe migration.
ponytail: text scan with comments and `$$` bodies blanked; schemas are dropped from names, so two schemas sharing a table name merge; ordering is path order, not the runner's.
"""
import os, re, stat, sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from header_config import MAX_BYTES, PRUNE, relpath  # noqa: E402
from route_auth_map import read  # noqa: E402

NAME = r"""(?:ONLY\s+)?(?:IF\s+(?:NOT\s+)?EXISTS\s+)?(?:"?\w+"?\.)?"?(\w+)"?"""
CREATE = re.compile(r"\bCREATE\s+(?:UNLOGGED\s+)?TABLE\s+" + NAME, re.I)
INDEX = re.compile(r"\bCREATE\s+(?:UNIQUE\s+)?INDEX\s+(?!CONCURRENTLY\b)(?:IF\s+NOT\s+EXISTS\s+)?(?:\S+\s+)?ON\s+" + NAME, re.I)
ALTER = re.compile(r"\bALTER\s+TABLE\s+" + NAME, re.I)
CONSTRAINT = re.compile(r"\bADD\s+(?:CONSTRAINT\s+\S+\s+)?(?:FOREIGN\s+KEY|CHECK)\b", re.I)
NOTNULL = re.compile(r"\bALTER\s+(?:COLUMN\s+)?\S+\s+SET\s+NOT\s+NULL\b", re.I)
RETYPE = re.compile(r"\bALTER\s+(?:COLUMN\s+)?\S+\s+(?:SET\s+DATA\s+)?TYPE\b", re.I)
SKIPFILE = re.compile(r"(?:^|[/_.-])(?:down|rollback|revert)(?:[/_.-]|$)", re.I)


def blank(t):
    """Comments and $$ bodies replaced by spaces, newlines kept, so statement offsets map to lines."""
    f = lambda m: re.sub(r"[^\n]", " ", m.group(0))
    return re.sub(r"\$(\w*)\$.*?\$\1\$|--[^\n]*|/\*.*?\*/", f, t, flags=re.S)


def files(root):
    out = []
    for dp, dn, fn in os.walk(root):
        dn[:] = [d for d in dn if d not in PRUNE]
        d = os.path.relpath(dp, root).replace(os.sep, "/")
        for f in fn:
            rel = f if d == "." else d + "/" + f
            if not f.endswith(".sql") or "migrat" not in rel.lower() or SKIPFILE.search(rel): continue
            try: st = os.lstat(os.path.join(dp, f))
            except OSError: continue
            if stat.S_ISREG(st.st_mode) and st.st_size <= MAX_BYTES: out.append(rel)
    return sorted(out)


def scan(docs):
    """docs: [(rel, text)] in migration order. Rows for statements on a table an earlier file created."""
    rows, made = [], set()
    for rel, text in docs:
        t = blank(text)
        here = {m.group(1).lower() for m in CREATE.finditer(t)}
        solo = len([x for x in t.split(";") if x.strip()]) == 1 and not re.search(r"^\s*BEGIN\b", t, re.I | re.M)
        pos = 0
        if re.search(r"\block_timeout\b", t, re.I): made |= here; continue
        for st in t.split(";"):
            line = text.count("\n", 0, pos + len(st) - len(st.lstrip())) + 1
            pos += len(st) + 1
            def add(rule, msg, tbl):
                if tbl.lower() in made and tbl.lower() not in here: rows.append((rel, line, rule, msg % tbl))
            m = INDEX.search(st)
            if m and solo: add("sql-index-not-concurrent", "CREATE INDEX without CONCURRENTLY blocks writes to %s while it builds", m.group(1))
            m = ALTER.search(st)
            if m:
                if CONSTRAINT.search(st) and not re.search(r"\bNOT\s+VALID\b", st, re.I): add("sql-constraint-validating", "ADD CONSTRAINT without NOT VALID scans %s under a lock", m.group(1))
                if NOTNULL.search(st): add("sql-set-not-null", "SET NOT NULL scans %s under an exclusive lock", m.group(1))
                if RETYPE.search(st): add("sql-alter-column-type", "ALTER COLUMN TYPE may rewrite %s under an exclusive lock", m.group(1))
        made |= here
    return rows


def main(argv):
    if len(argv) != 2 or not os.path.isdir(argv[1]):
        print("usage: migration_lock_map.py DIR", file=sys.stderr); return 2
    root, docs = argv[1], []
    for rel in files(root):
        t = read(root, rel)
        if t is not None: docs.append((rel, t))
    rows = [(relpath(os.path.join(root, a), root), b, c, d) for a, b, c, d in scan(docs)]
    for r in rows: print("%s\t%d\t%s\t%s" % r)
    print("migration-lock: %d files, %d leads; silence is not proof of a safe migration" % (len(docs), len(rows)) if docs else "migration-lock: no migration files", file=sys.stderr)
    return 0


if __name__ == "__main__": sys.exit(main(sys.argv))
