#!/usr/bin/env python3
"""List and aggregate calls in tenant_scope_check.py: unfiltered calls are HIGH, other unscoped filters are leads,
scoped calls are silent, a `where` built elsewhere is counted once, and service, repository and src/lib folders
are scanned while seeds, scripts, migrations and workers are not. Writes only under a temporary directory."""
import json, os, subprocess, sys, tempfile, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOL = os.path.join(ROOT, ".claude/skills/deep-code-review/scripts/tenant_scope_check.py")
HUB = os.path.join(ROOT, ".claude/skills/deep-code-review/scripts/review_checks.sh")
SCHEMA = """model Note {
  id          String @id
  workspaceId String
}
"""


def run(files):
    """Scan a throwaway tree holding the schema plus `files`; return (rows as (path, line, severity), JSON summary, stdout)."""
    with tempfile.TemporaryDirectory() as d:
        for rel, text in {"prisma/schema.prisma": SCHEMA, **files}.items():
            p = os.path.join(d, rel)
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p, "w") as f:
                f.write(text)
        out = subprocess.run([sys.executable, "-I", TOOL, d], capture_output=True, text=True, check=True).stdout
    j = json.loads(out.splitlines()[-1])
    return [(f["file"], f["line"], f["severity"]) for f in j["findings"]], j, out


def one(call):
    """Severities reported for a single call in a server file."""
    return [s for _, _, s in run({"server/a.ts": "export const f = () => " + call + ";\n"})[0]]


class ListCalls(unittest.TestCase):
    def test_no_or_empty_where_is_high(self):
        for call in ("db.note.findMany()", "db.note.findMany({})", "db.note.findMany({ where: {} })",
                     "db.note.findMany({ where: {  /* later */ } })", "db.note.findMany({ select: { id: true } })",
                     "db.note.count()", "db.note.aggregate({ _max: { id: true } })", "db.note.groupBy({ by: ['id'] })",
                     "db.note.findMany<Row>()", "db.note.findMany<Pick<Row, 'id'>>({})",
                     "db.note.findMany({\n  orderBy: { id: 'asc' },\n},\n)"):
            with self.subTest(call=call):
                self.assertEqual(one(call), ["HIGH"])

    def test_unscoped_filter_is_a_lead(self):
        for call in ("db.note.findMany({ where: { id: { in: ids } } })", "db.note.count({ where: { title } })",
                     "db.note.findMany({ where: { OR: [{ workspaceId }, { open: true }] } })",
                     "db.note.findMany({ where: { [field]: value } })"):
            with self.subTest(call=call):
                self.assertEqual(one(call), ["LEAD"])
        rows = run({"server/a.ts": "db.note.findMany({ where: { id: { in: ids } } });\n"})[1]["findings"]
        self.assertIn("filters by id but not workspaceId", rows[0]["message"])

    def test_scoped_and_suppressed_calls_are_silent(self):
        for call in ("db.note.findMany({ where: { workspaceId } })", "db.note.count({ where: { AND: [{ workspaceId }] } })",
                     "db.note.findMany({ ...page, where: { workspaceId: ws.id } })", "db.other.findMany()"):
            with self.subTest(call=call):
                self.assertEqual(one(call), [])
        self.assertEqual(run({"server/a.ts": "// tenant-scope-ok: admin report\ndb.note.findMany();\n"})[0], [])

    def test_where_built_elsewhere_is_one_count_line(self):
        src = ("db.note.findMany({ where });\ndb.note.findMany({ where: filter });\ndb.note.count({ where: build(x) });\n"
               "db.note.findMany(args);\ndb.note.findMany({ ...args });\ndb.note.findMany({ where: { ...filter } });\n")
        rows, j, out = run({"server/a.ts": src, "server/b.ts": "db.note.findMany({ where });\n"})
        self.assertEqual(rows, [])
        self.assertEqual(j["list_where_variable"], 7)
        self.assertEqual(out.count("7 list calls on tenant models"), 1)
        self.assertNotIn("list calls", run({"server/a.ts": "db.note.findMany({ where: { workspaceId } });\n"})[2])

    def test_data_folders_are_scanned_and_batch_code_is_not(self):
        bad = "db.note.findMany();\n"
        scanned = ["src/lib/x.ts", "apps/web/src/lib/x.ts", "src/services/notes.ts", "repositories/note.ts",
                   "app/api/workers/route.ts"]
        skipped = ["prisma/seed.ts", "src/lib/seed.ts", "src/lib/seeds/a.ts", "services/migrations/a.ts",
                   "services/workers/a.ts", "server/scripts/a.ts", "services/mail.worker.ts",
                   "repositories/__tests__/a.ts", "lib/util.ts",
                   "src/lib/seeders/a.ts", "services/cron/a.ts"]
        rows = run({p: bad for p in scanned + skipped})[0]
        self.assertEqual(sorted(p for p, _, _ in rows), sorted(scanned))

    def test_single_row_checks_keep_their_reach(self):
        call = "db.note.delete({ where: { id } });\n"
        self.assertEqual([s for _, _, s in run({"server/scripts/a.ts": call})[0]], ["HIGH"])
        self.assertEqual([s for _, _, s in run({"services/a.ts": call})[0]], ["HIGH"])

    def test_hub_shows_leads_and_the_count(self):
        with tempfile.TemporaryDirectory() as d:
            for rel, text in {"prisma/schema.prisma": SCHEMA,
                              "server/a.ts": "db.note.findMany({ where: { title } });\ndb.note.findMany({ where });\n"}.items():
                p = os.path.join(d, rel)
                os.makedirs(os.path.dirname(p), exist_ok=True)
                with open(p, "w") as f:
                    f.write(text)
            git = ["git", "-C", d, "-c", "user.email=a@example.com", "-c", "user.name=Acme"]
            for args in (["init", "-q"], ["add", "-A"], ["commit", "-qm", "fixture"]):
                subprocess.run(git + args, check=True)
            r = subprocess.run(["bash", HUB, "--full", "--repo", d], capture_output=True, text=True,
                               env={**os.environ, "PATH": "/usr/bin:/bin"})
        self.assertIn('"rule": "tenant-list-lead"', r.stdout)
        self.assertIn("1 list calls with a where built elsewhere were not judged", r.stderr)


if __name__ == "__main__":
    unittest.main()
