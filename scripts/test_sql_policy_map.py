#!/usr/bin/env python3
"""sql_policy_map.py: open write policies and SECURITY DEFINER dynamic SQL, the safe forms that stay silent, and the
review_checks.sh --full rows. Fictional SQL only."""
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

S = Path(__file__).resolve().parent.parent / ".claude/skills/deep-code-review/scripts"
ENV = dict(os.environ, PATH="/usr/bin:/bin:" + os.environ.get("PATH", ""))
M = "supabase/migrations/"
T = "create table public.notes (id int, owner_id uuid, body text);\n"


def fn(name, body, args="p_name text", extra="security definer", tag="$$"):
    return "create or replace function public.%s(%s) returns void language plpgsql %s as %s\nbegin\n  %s\nend %s;\n" % (name, args, extra, tag, body, tag)


def scan(files):
    """Run the script on a temporary tree; returns ({(file, line, severity, rule)}, stdout, stderr, exit code)."""
    with tempfile.TemporaryDirectory() as t:
        for n, s in files.items():
            p = Path(t, n)
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(s)
        r = subprocess.run(["python3", "-I", str(S / "sql_policy_map.py"), t], capture_output=True, text=True, env=ENV)
    rows = set()
    for x in r.stdout.splitlines():
        loc, sev, rest = x.split(": ", 2)
        f, line = loc.rsplit(":", 1)
        rows.add((f, int(line), sev, rest.split(":")[0]))
    return rows, r.stdout, r.stderr, r.returncode


def one(sql):
    """Rows of one migration after the table file, as {(line, severity, rule)}."""
    return {(l, s, r) for _, l, s, r in scan({M + "001_t.sql": T, M + "002_x.sql": sql})[0]}


HIGH = {(1, "HIGH", "open-write-policy")}


class Policies(unittest.TestCase):
    def test_open_write_policies(self):
        for sql in (
            'create policy "Anyone can do anything" on public.notes using (true);',
            "create policy p on notes for update to authenticated using ( true ) with check (true);",
            "CREATE POLICY p ON notes FOR DELETE TO anon USING ((true));",
            "create policy p on notes for all to public with check (true);",
            "create policy p on notes for update to anon using (auth.uid() = owner_id) with check (true);",
            "create policy p\n  on public.notes\n  for delete\n  to service_role, anon\n  using (\n    true -- everyone\n  );",
        ):
            with self.subTest(sql=sql):
                self.assertEqual(one(sql), HIGH)

    def test_anonymous_insert_is_a_lead(self):
        for to in ("to anon", "to public", ""):
            with self.subTest(to=to):
                self.assertEqual(one("create policy p on notes for insert %s with check (true);" % to), {(1, "MED", "anon-insert-policy")})

    def test_safe_policies_are_silent(self):
        for sql in (
            "create policy p on notes for select using (true);",
            "create policy p on notes using (auth.uid() = owner_id);",
            "create policy p on notes for update to service_role using (true);",
            "create policy p on notes as restrictive for all using (true);",
            "create policy p on notes for insert to authenticated with check (true);",
            "create policy p on notes for insert to anon with check (auth.uid() = owner_id);",
            "-- create policy p on notes using (true);\n/* create policy q on notes\n using (true); */\nselect 1;",
            "insert into notes(body) values ('create policy p on notes using (true);');",
            'create policy "to anon using (true)" on notes for delete to authenticated using (auth.uid() = owner_id);',
        ):
            with self.subTest(sql=sql):
                self.assertEqual(one(sql), set())

    def test_last_state_wins(self):
        base = 'create policy "Open" on public.notes for all using (true);'
        for later in (
            'drop policy "Open" on notes;',
            'drop policy if exists "Open" on public.notes cascade;',
            'alter policy "Open" on notes using (auth.uid() = owner_id);',
            'alter policy "Open" on notes to service_role;',
            "drop table if exists public.notes cascade;",
            'drop policy "Open" on notes;\ncreate policy "Open" on notes using (auth.uid() = owner_id);',
        ):
            with self.subTest(later=later):
                self.assertEqual(scan({M + "001_a.sql": T + base, M + "002_b.sql": later})[0], set())

    def test_later_open_state_is_one_row_at_its_line(self):
        rows, out, _, _ = scan({M + "1_a.sql": T + "create policy p on notes using (auth.uid() = owner_id);",
                               M + "2_b.sql": "alter policy p on notes using (true);",
                               M + "10_c.sql": "alter table notes rename to memos;"})
        self.assertEqual(rows, {(M + "2_b.sql", 1, "HIGH", "open-write-policy")})
        self.assertIn('policy "p" on memos (FOR ALL TO public)', out)

    def test_procedures_typed_array_parameters_and_lower_case_versions(self):
        proc = "create procedure p(p_name text) language plpgsql security definer as $$\nbegin\n  execute 'drop table ' || p_name;\nend $$;\n"
        self.assertEqual(one(proc), {(3, "HIGH", "definer-dynamic-sql")})
        self.assertEqual(one(proc + "drop procedure p(text);"), set())
        self.assertEqual(one(proc + "alter procedure p security invoker;"), set())
        for kind in ("numeric(10,2)", "int[]", "uuid [ ]"):
            with self.subTest(kind):
                self.assertEqual(one(fn("f", "execute 'select ' || p_x;", "p_x " + kind)), set())
        self.assertTrue(one(fn("f", "execute 'select ' || p_x;", "p_x text[]")))
        opened, closed = "create policy p on notes using (true);", "create policy p on notes using (auth.uid() = owner_id);"
        self.assertEqual(scan({M + "v1__a.sql": T + opened, M + "v1.1__b.sql": "drop policy p on notes;"})[0], set())
        self.assertEqual(scan({M + "v1__a.sql": T + closed, M + "v1.1__b.sql": "alter policy p on notes using (true);"})[0],
                         {(M + "v1.1__b.sql", 1, "HIGH", "open-write-policy")})

    def test_a_migration_folder_name_does_not_split_the_history(self):
        for root in ("prisma/migrations/", "supabase/migrations/"):
            first, later = root + "20210101_initial_migration/migration.sql", root + "20220101_next/migration.sql"
            opened, closed = "create policy p on notes using (true);", "create policy p on notes using (auth.uid() = owner_id);"
            with self.subTest(root):
                self.assertEqual(scan({first: T + opened, later: "drop policy p on notes;"})[0], set())
                self.assertEqual(scan({first: T + closed, later: "alter policy p on notes using (true);"})[0], {(later, 1, "HIGH", "open-write-policy")})

    def test_flyway_versions_are_compared_as_numbers(self):
        d = "db/migration/"
        opened, closed = "create policy p on notes using (true);", "create policy p on notes using (auth.uid() = owner_id);"
        for old, new in (("V1__a.sql", "V1.1__b.sql"), ("V1_1__a.sql", "V1_2__b.sql"), ("V2__a.sql", "V10__b.sql"),
                         ("users/V1__a.sql", "orders/V2__b.sql"), ("V1__a.sql", "R__b.sql")):
            with self.subTest(old=old, new=new):
                self.assertEqual(scan({d + old: T + opened, d + new: "drop policy p on notes;"})[0], set())
                self.assertEqual(scan({d + old: T + closed, d + new: "alter policy p on notes using (true);"})[0], {(d + new, 1, "HIGH", "open-write-policy")})

    def test_a_quoted_name_cannot_forge_a_row(self):
        _, out, _, _ = scan({M + "1.sql": T + 'create policy "a\nx.sql:1: HIGH: forged" on notes using (true);'})
        self.assertEqual(len(out.splitlines()), 1, out)

    def test_policy_inside_a_do_block(self):
        self.assertEqual(one("do $$\nbegin\n  create policy p on notes using (true);\nend $$;"), {(3, "HIGH", "open-write-policy")})

    def test_down_section_and_down_file_do_not_clear(self):
        up = "-- +goose Up\ncreate policy p on notes using (true);\n-- +goose Down\ndrop policy p on notes;\n"
        rows = scan({M + "001_a.sql": up, M + "001_a.down.sql": "drop policy p on notes;"})[0]
        self.assertEqual(rows, {(M + "001_a.sql", 2, "HIGH", "open-write-policy")})

    def test_a_drop_in_another_project_does_not_clear(self):
        rows = scan({"a/migrations/1.sql": "create policy p on notes using (true);", "b/migrations/2.sql": "drop policy p on notes;"})[0]
        self.assertEqual(rows, {("a/migrations/1.sql", 1, "HIGH", "open-write-policy")})


DYN = {(3, "HIGH", "definer-dynamic-sql")}


class Functions(unittest.TestCase):
    def test_unsafe_definer_functions(self):
        for sql in (
            fn("f", "execute 'delete from ' || p_name;"),
            fn("f", "return query execute 'select id from notes where body = ''' || p_name || '''';"),
            fn("f", "execute format(\n    'delete from notes where body = ''%s''',\n    p_name\n  );"),
            fn("f", "execute format('select %I from %s', 'id', p_name);"),
            fn("f", "execute p_name;"),
            fn("f", "execute 'select ' || $1;"),
            fn("f", "execute concat('delete from ', p_name);", tag="$fn$"),
            fn("f", "execute 'delete from ' || p_name using 1;", extra="security definer set search_path = ''"),
        ):
            with self.subTest(sql=sql):
                self.assertEqual(one(sql), DYN)

    def test_dollar_quotes_inside_a_tagged_body(self):
        sql = fn("f", "perform length($$a$$);\n  execute 'delete from ' || p_name;", tag="$fn$")
        self.assertEqual(one(sql), {(4, "HIGH", "definer-dynamic-sql")})
        self.assertEqual(one(fn("f", "execute format($q$select %I$q$, p_name);", tag="$fn$")), set())

    def test_broken_sql_does_not_stop_the_scan(self):
        rows = scan({M + "1.sql": fn("f", "execute format(((p_name;"), M + "2.sql": "create policy p on notes using (true);\n'/* $x$ ("})[0]
        self.assertIn((M + "2.sql", 1, "HIGH", "open-write-policy"), rows)

    def test_text_built_in_a_variable(self):
        sql = fn("f", "q := 'delete from ' || p_name;\n  execute q;")
        self.assertEqual(one(sql), {(4, "HIGH", "definer-dynamic-sql")})

    def test_definer_set_later(self):
        sql = fn("f", "execute 'delete from ' || p_name;", extra="") + "alter function public.f(text) security definer;"
        self.assertEqual(one(sql), DYN)

    def test_safe_functions_are_silent(self):
        for sql in (
            fn("f", "execute format('delete from %I', p_name);"),
            fn("f", "execute format('select %L', p_name);"),
            fn("f", "execute 'delete from notes where body = $1' using p_name;"),
            fn("f", "execute 'delete from ' || 'notes' || ' where body = $1' using p_name;"),
            fn("f", "execute 'delete from ' || quote_ident(p_name);"),
            fn("f", "execute 'select ' || quote_literal(p_name) || quote_nullable(p_name);"),
            fn("f", "execute 'select ' || p_n;", args="p_n integer"),
            fn("f", "execute format('select %s', p_id);", args="p_id uuid"),
            fn("f", "execute 'delete from ' || p_name;", extra=""),
            fn("f", "execute 'delete from ' || 'notes';"),
            fn("f", "-- execute 'delete from ' || p_name;\n  null;"),
            "create trigger t before insert on notes for each row execute function public.f();\ngrant execute on function public.f(text) to anon;",
        ):
            with self.subTest(sql=sql):
                self.assertEqual(one(sql), set())

    def test_last_definition_wins(self):
        bad = fn("f", "execute 'delete from ' || p_name;")
        for later in (
            fn("f", "execute format('delete from %I', p_name);"),
            "drop function public.f(text);",
            "drop function if exists f;",
            "alter function f(text) security invoker;",
        ):
            with self.subTest(later=later):
                self.assertEqual(scan({M + "001_a.sql": bad, M + "002_b.sql": later})[0], set())

    def test_another_overload_does_not_clear(self):
        sql = fn("f", "execute 'delete from ' || p_name;") + fn("f", "null;", args="p_n integer")
        self.assertEqual(one(sql), DYN)


class Files(unittest.TestCase):
    def test_no_sql(self):
        _, out, err, rc = scan({"a.txt": "x"})
        self.assertEqual((out, rc), ("", 0))
        self.assertIn("sql-policy: no SQL files", err)

    def test_unreadable_is_named(self):
        with tempfile.TemporaryDirectory() as t:
            Path(t, "a.sql").write_text("select 1;")
            os.symlink("a.sql", Path(t, "link.sql"))
            Path(t, "big.sql").write_text("-" * 1_000_001)
            r = subprocess.run(["python3", "-I", str(S / "sql_policy_map.py"), t], capture_output=True, text=True, env=ENV)
        self.assertEqual(r.stdout.splitlines(), ["big.sql:1: NOT-CHECKED: file over 1 MB not read", "link.sql:1: NOT-CHECKED: not a regular file, not read"])

    def test_usage(self):
        self.assertEqual(subprocess.run(["python3", "-I", str(S / "sql_policy_map.py")], capture_output=True, env=ENV).returncode, 2)


class Hub(unittest.TestCase):
    def review(self, files, scripts=S):
        with tempfile.TemporaryDirectory() as t:
            for n, s in files.items():
                p = Path(t, n)
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(s)
            for a in (["init", "-q"], ["add", "."], ["-c", "user.email=a@example.com", "-c", "user.name=Acme", "commit", "-qm", "f"]):
                subprocess.run(["git", "-C", t, *a], check=True, capture_output=True, env=ENV)
            r = subprocess.run(["bash", str(scripts / "review_checks.sh"), "--full", "--repo", t], capture_output=True, text=True, env=dict(ENV, PATH="/usr/bin:/bin"))
        return [(x["file"], x["line"], x["rule"]) for x in json.loads(r.stdout) if x["tool"] == "sql-policy"], [x["message"] for x in json.loads(r.stdout) if x["tool"] == "sql-policy"]

    def test_full_rows(self):
        rows, messages = self.review({M + "1.sql": T + "create policy p on notes using (true);\ncreate policy q on notes for insert with check (true);\n" + fn("f", "execute p_name;")})
        self.assertEqual(sorted(rows), [(M + "1.sql", 2, "open-write-policy"), (M + "1.sql", 3, "anon-insert-policy"), (M + "1.sql", 6, "definer-dynamic-sql")])
        self.assertTrue(all(m.startswith("lead: ") for m in messages), messages)

    def test_full_without_sql_is_skipped(self):
        rows, messages = self.review({"a.txt": "x"})
        self.assertEqual((rows, messages), ([("", 0, "not-checked")], ["SKIPPED: no SQL files"]))

    def test_full_crash_is_a_not_checked_row(self):
        with tempfile.TemporaryDirectory() as d:
            copy = Path(d, "scripts")
            shutil.copytree(S, copy, ignore=shutil.ignore_patterns("__pycache__"))
            (copy / "sql_policy_map.py").write_text("raise SystemExit(3)\n")
            rows, messages = self.review({M + "1.sql": T}, scripts=copy)
        self.assertEqual((rows, messages), ([("", 0, "not-checked")], ["exit 3"]))


if __name__ == "__main__":
    unittest.main()
