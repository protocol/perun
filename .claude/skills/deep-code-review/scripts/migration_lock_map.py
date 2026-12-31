#!/usr/bin/env python3
"""migration_lock_map.py DIR -- deterministic lead-finder for Postgres migration statements that lock or rewrite a table an EARLIER migration created. Report-only, stdlib only.

Usage: python3 -I migration_lock_map.py [--collapse-old] DIR

Read this when you review SQL migrations: a plain index build, a validating constraint, SET NOT NULL or a column type change holds a lock that blocks writes (or all access) while it scans or rewrites a table that already holds data.
Rows are `file<TAB>line<TAB>rule<TAB>message`; stderr gets one summary line. Rules, each on a table created by an earlier migration file (files sorted by path; a table created in the SAME file is empty and never reported):
- `sql-index-not-concurrent`: `CREATE [UNIQUE] INDEX` without `CONCURRENTLY` (one row for each such statement when it is the file's one statement and the file opens no `BEGIN`; in a longer file or after `BEGIN`, one row for each file, at the first such index, with the count: the build holds the same lock, and in a transactional run holds it until the whole migration commits, so the other statements are no reason for silence; `CONCURRENTLY` cannot run inside a transaction, so the fix is a migration of its own);
- `sql-constraint-validating`: `ADD [CONSTRAINT n] FOREIGN KEY|CHECK` without `NOT VALID`;
- `sql-set-not-null`: `ALTER COLUMN c SET NOT NULL`;
- `sql-alter-column-type`: `ALTER COLUMN c [SET DATA] TYPE`.
Only `.sql` files whose path contains `migrat` are read; `down`/`rollback`/`revert` files are skipped. Files under a folder named `mysql`, `mariadb`, `sqlite` or `sqlite3` (whole name, any case, inside DIR) are left out and counted in the summary line; known miss: PostgreSQL files kept in a folder called `mysql`. A file that sets `lock_timeout` is skipped (the lock wait is already bounded by design). A row is a lead, never a finding: a small table makes the lock brief, and a runner that cannot split a file may make the fix a larger change. SILENCE IS NOT PROOF of a safe migration.
--collapse-old (the hub's --full): when more than 3 rows sit in files that no commit dated in the last 90 days touches, they become one
`sql-old-migration-summary` row with the count and that date (REVIEW_FIXTURE_ROWS=all keeps every row). A shallow copy, no git,
a git error, an unreadable commit date, an untracked file or an uncommitted edit keeps the rows.
ponytail: text scan with comments and `$$` bodies blanked; schemas are dropped from names, so two schemas sharing a table name merge; ordering is path order, not the runner's.
"""
import datetime, os, re, stat, subprocess, sys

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
OTHER_DB = {"mysql", "mariadb", "sqlite", "sqlite3"}


def blank(t):
    """Comments and $$ bodies replaced by spaces, newlines kept, so statement offsets map to lines."""
    f = lambda m: re.sub(r"[^\n]", " ", m.group(0))
    return re.sub(r"\$(\w*)\$.*?\$\1\$|--[^\n]*|/\*.*?\*/", f, t, flags=re.S)


def files(root):
    """(sorted paths of the migration files to read, number left out because a folder in the path is named for another database)."""
    out, left = [], []
    for dp, dn, fn in os.walk(root):
        dn[:] = [d for d in dn if d not in PRUNE]
        d = os.path.relpath(dp, root).replace(os.sep, "/")
        for f in fn:
            rel = f if d == "." else d + "/" + f
            if not f.endswith(".sql") or "migrat" not in rel.lower() or SKIPFILE.search(rel): continue
            try: st = os.lstat(os.path.join(dp, f))
            except OSError: continue
            if not stat.S_ISREG(st.st_mode) or st.st_size > MAX_BYTES: continue
            if OTHER_DB.intersection(rel.lower().split("/")[:-1]): left.append(rel)
            else: out.append(rel)
    return sorted(out), left


def scan(docs):
    """docs: [(rel, text)] in migration order. Rows for statements on a table an earlier file created."""
    rows, made = [], set()
    for rel, text in docs:
        t = blank(text)
        here = {m.group(1).lower() for m in CREATE.finditer(t)}
        solo = len([x for x in t.split(";") if x.strip()]) == 1 and not re.search(r"^\s*BEGIN\b", t, re.I | re.M)
        pos, more = 0, []  # more: (line, table) of each index in a file with other statements
        if re.search(r"\block_timeout\b", t, re.I): made |= here; continue
        for st in t.split(";"):
            line = text.count("\n", 0, pos + len(st) - len(st.lstrip())) + 1
            pos += len(st) + 1
            def add(rule, msg, tbl):
                if tbl.lower() in made and tbl.lower() not in here: rows.append((rel, line, rule, msg % tbl))
            m = INDEX.search(st)
            if m and solo: add("sql-index-not-concurrent", "CREATE INDEX without CONCURRENTLY blocks writes to %s while it builds", m.group(1))
            elif m and m.group(1).lower() in made - here: more.append((line, m.group(1)))
            m = ALTER.search(st)
            if m:
                if CONSTRAINT.search(st) and not re.search(r"\bNOT\s+VALID\b", st, re.I): add("sql-constraint-validating", "ADD CONSTRAINT without NOT VALID scans %s under a lock", m.group(1))
                if NOTNULL.search(st): add("sql-set-not-null", "SET NOT NULL scans %s under an exclusive lock", m.group(1))
                if RETYPE.search(st): add("sql-alter-column-type", "ALTER COLUMN TYPE may rewrite %s under an exclusive lock", m.group(1))
        if more: rows.append((rel, more[0][0], "sql-index-not-concurrent", "%d index build(s) without CONCURRENTLY in a migration of several statements (first on %s): PostgreSQL blocks writes to the table while each one builds, and until the migration ends when it runs in one transaction; use CONCURRENTLY, one index per migration" % (len(more), more[0][1])))
        made |= here
    return rows


def old_files(root, days=90):
    """Paths under root, tracked at HEAD, that no commit dated in the last `days` days touched (a merge commit is compared
    with each parent and counts on its own date) and that have no uncommitted change. Empty when history cannot prove it: shallow
    copy, no git, an unreadable commit date, any git error. A fast-forward leaves no record, so it cannot be seen. Reads only."""
    def git(*a):
        return os.fsdecode(subprocess.run(["git", "-C", root, "--no-replace-objects", "-c", "core.fsmonitor=false", "-c", "log.showSignature=false", "-c", "log.showRoot=true", *a],
                                          capture_output=True, check=True, env=dict(os.environ, GIT_NO_LAZY_FETCH="1")).stdout)

    def names(*a):
        return {x.lstrip("\n") for x in git(*a).split("\0")}
    try:
        if git("rev-parse", "--is-shallow-repository").strip() != "false": return set()
        if not all(d.strip("0").isdigit() for d in git("log", "--format=%ct", "HEAD").split("\n")[:-1]): return set()  # unreadable date
        # --since-as-filter, not --since: one commit with an old clock must not stop the walk and hide newer changes below it
        recent = names("log", "--diff-merges=separate", "--since-as-filter=%d.days" % days, "--no-renames", "--relative", "--name-only", "--format=", "-z", "HEAD")
        dirty = names("diff-index", "--name-only", "--no-renames", "--relative", "-z", "HEAD")
        return names("ls-tree", "-r", "--name-only", "-z", "HEAD") - recent - dirty
    except (OSError, subprocess.CalledProcessError):
        return set()


def collapse(rows, old, days=90):
    """rows with those in `old` files replaced by one count row; unchanged when there are 3 or fewer of them."""
    hit = [r for r in rows if r[0] in old]
    if len(hit) <= 3: return rows
    since = datetime.date.today() - datetime.timedelta(days=days)
    msg = "%d migration-lock hits in old migrations (showing 3 of %d; REVIEW_FIXTURE_ROWS=all for every row): %s; no commit dated after %s touches these files (a fast-forward of an old branch cannot be seen)" % (
        len(hit), len(hit), ", ".join("%s:%d" % (relpath(r[0], "."), r[1]) for r in hit[:3]), since.isoformat())
    return [r for r in rows if r[0] not in old] + [(".", 0, "sql-old-migration-summary", msg)]


def main(argv):
    old = argv[1:2] == ["--collapse-old"]
    if old: argv = argv[:1] + argv[2:]
    if len(argv) != 2 or not os.path.isdir(argv[1]):
        print("usage: migration_lock_map.py [--collapse-old] DIR", file=sys.stderr); return 2
    root, docs = argv[1], []
    names, left = files(root)
    for rel in names:
        t = read(root, rel)
        if t is not None: docs.append((rel, t))
    rows = scan(docs)
    shown = collapse(rows, old_files(root)) if old and rows and os.environ.get("REVIEW_FIXTURE_ROWS", "").lower() not in ("all", "1", "true") else rows
    homes = [re.match(r"(?i)(?:[^/]+/)*?(?:%s)(?=/)" % "|".join(OTHER_DB), p).group() for p in left]  # the folder that carries the name
    shown = shown + [(d, 0, "not-checked", "%d migration file(s) not read: in a folder named for MySQL or SQLite" % homes.count(d)) for d in sorted(set(homes))]
    shown = [(a if a == "." else relpath(os.path.join(root, a), root), b, c, d) for a, b, c, d in shown]
    for r in shown: print("%s\t%d\t%s\t%s" % r)
    out = ", %d files left out (MySQL or SQLite folder)" % len(left) if left else ""
    print("migration-lock: %d files, %d leads%s; silence is not proof of a safe migration" % (len(docs), len(rows), out) if docs or left else "migration-lock: no migration files", file=sys.stderr)
    return 0


if __name__ == "__main__": sys.exit(main(sys.argv))
