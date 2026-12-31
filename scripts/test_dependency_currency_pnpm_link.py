#!/usr/bin/env python3
"""dependency_currency.py: a lockfile entry without a plain version (pnpm link or alias, npm link, yarn alias) is not "no entry"; a missing package still is.
Fictional fixtures, offline."""
import datetime
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / ".claude/skills/deep-code-review/scripts"))
import dependency_currency as D  # noqa: E402

V9 = """importers:
  api:
    dependencies:
      '@acme/app':
        specifier: workspace:*
        version: link:../app
      '@acme/ui_kit':
        specifier: ^1.2.0
        version: link:../ui_kit
      left-pad:
        specifier: ^1.0.0
        version: 1.3.0(react@18.2.0)
"""
V5 = """dependencies:
  '@acme/app': link:../app
  left-pad: 1.3.0_react@18.2.0
"""


def notes(txt, importer, specs):
    locked = {n: [v] for n, v in D.p_pnpm_root(txt)[importer].items()}
    return [(r["name"], r["note"]) for r in D.drift_rows("api/package.json", specs, locked, "npm")]


class Link(unittest.TestCase):
    def test_link_entries_are_kept_in_both_lock_forms(self):
        self.assertEqual(D.p_pnpm_root(V9)["api"], {"@acme/app": "for workspace:*", "@acme/ui_kit": "for ^1.2.0", "left-pad": "1.3.0"})
        self.assertEqual(D.p_pnpm_root(V5)["."], {"@acme/app": "link:../app", "left-pad": "1.3.0"})

    def test_workspace_spec_and_range_on_a_linked_package_are_satisfied(self):
        self.assertEqual(notes(V9, "api", [("@acme/app", "workspace:*"), ("@acme/ui_kit", "^1.2.0"), ("left-pad", "^1.0.0")]), [])
        self.assertEqual(notes(V5, ".", [("@acme/app", "workspace:*")]), [])

    def test_a_missing_workspace_package_and_a_real_drift_still_report(self):
        rows = notes(V9, "api", [("@acme/gone", "workspace:*"), ("left-pad", "^2.0.0")])
        self.assertEqual([n for n, _ in rows], ["@acme/gone", "left-pad"])
        self.assertIn("no entry", rows[0][1])

    def test_alias_and_catalog_entries_exist_and_an_alias_range_is_compared(self):
        lock = """importers:
  .:
    devDependencies:
      typescript:
        specifier: 'catalog:'
        version: typescript@7.1.2
      ts6:
        specifier: npm:@acme/ts6@^6.0.0
        version: '@acme/ts6@6.0.2(react@18.2.0)'
      old:
        specifier: npm:other@^2.0.0
        version: other@1.0.0
      tool:
        specifier: github:acme/tool
        version: https://codeload.github.com/acme/tool/tar.gz/abc123
"""
        specs = [("typescript", "catalog:"), ("ts6", "npm:@acme/ts6@^6.0.0"), ("old", "npm:other@^2.0.0"), ("tool", "github:acme/tool"), ("gone", "npm:gone@^1.0.0"),
                 ("cat", "catalog:"), ("local", "file:../local"), ("linked", "link:../linked"), ("repo", "git+https://example.com/acme/repo.git")]
        rows = notes(lock, ".", specs)
        self.assertEqual([n for n, _ in rows], ["old", "gone", "cat", "local", "linked", "repo"])
        self.assertIn("pins 1.0.0", rows[0][1])
        self.assertTrue(all("no entry" in note for _, note in rows[1:]))

    def test_npm_links_exist_and_a_missing_package_still_reports(self):
        v3 = {"lockfileVersion": 3, "packages": {"": {"workspaces": ["pkg/*"]}, "node_modules/@acme/core": {"resolved": "pkg/core", "link": True},
                                                 "node_modules/@acme/cli": {"resolved": "file:../cli", "link": True}, "node_modules/left-pad": {"version": "1.3.0"}}}
        manifest = {"dependencies": {"@acme/core": "*", "@acme/cli": "file:../cli", "left-pad": "^2.0.0", "@acme/gone": "*"}}
        with tempfile.TemporaryDirectory() as t:
            for name, body in (("package-lock.json", v3), ("package.json", manifest)):
                (Path(t) / name).write_text(json.dumps(body))
            rows = [r for r in D.collect(t, ["package-lock.json", "package.json"], None)[1] if r["status"] == "drift"]
        self.assertEqual([(r["name"], "no entry" in r["note"], r["current"]) for r in rows], [("left-pad", False, "1.3.0"), ("@acme/gone", True, "")])

    def test_yarn_aliases_exist_under_the_manifest_name(self):
        lock = ('"@acme/native@npm:tool@7.0.2, tool@npm:^5.6 || 7":\n  version: 7.0.2\n\n'
                '"emoji@npm:emoji-lazy@latest":\n  version: 3.0.1-j\n\n"left-pad@npm:^1.0.0":\n  version: 1.3.0\n')
        manifest = {"dependencies": {"@acme/native": "npm:tool@7.0.2", "emoji": "npm:emoji-lazy@latest", "left-pad": "^1.0.0", "gone": "npm:gone@^1.0.0"}}
        with tempfile.TemporaryDirectory() as t:
            (Path(t) / "yarn.lock").write_text(lock)
            (Path(t) / "package.json").write_text(json.dumps(manifest))
            deps, rows = D.collect(t, ["package.json", "yarn.lock"], None)[:2]
        self.assertEqual([r["name"] for r in rows if r["status"] == "drift"], ["gone"])
        self.assertNotIn("@acme/native", [d[2] for d in deps])


def drift(lockname, lock, deps):
    """(name, note) of every drift row for a package.json with `deps` beside one lockfile."""
    with tempfile.TemporaryDirectory() as t:
        (Path(t) / lockname).write_text(lock)
        (Path(t) / "package.json").write_text(json.dumps({"dependencies": deps}))
        return [(r["name"], r["note"]) for r in D.collect(t, ["package.json", lockname], None)[1] if r["status"] == "drift"]


def aliased(name, real, ver):
    """The five lockfile forms of `name`, an alias of `real` at `ver`."""
    return {"npm lock 1": ("package-lock.json", json.dumps({"lockfileVersion": 1, "dependencies": {name: {"version": f"npm:{real}@{ver}"}}})),
            "npm lock 3": ("package-lock.json", json.dumps({"lockfileVersion": 3, "packages": {"": {}, f"node_modules/{name}": {"name": real, "version": ver}}})),
            "pnpm 5": ("pnpm-lock.yaml", f"lockfileVersion: 5.4\ndependencies:\n  '{name}': /{real}/{ver}_react@18.2.0\n"),
            "pnpm 6": ("pnpm-lock.yaml", f"lockfileVersion: '6.0'\ndependencies:\n  '{name}':\n    specifier: x\n    version: /{real}@{ver}(react@18.2.0)\n"),
            "pnpm 9": ("pnpm-lock.yaml", f"lockfileVersion: '9.0'\nimporters:\n  .:\n    dependencies:\n      '{name}':\n        specifier: x\n        version: '{real}@{ver}'\n"),
            "yarn": ("yarn.lock", f'"{name}@npm:{real}@^4.0.0":\n  version: {ver}\n')}


class Alias(unittest.TestCase):
    def test_alias_is_compared_by_package_name_and_range(self):
        for name, real in (("foo", "bar"), ("@acme/foo", "@acme/bar")):
            for form, (lockname, lock) in aliased(name, real, "4.1.0").items():
                for case, spec, bad in (("current", f"npm:{real}@^4.0.0", False), ("outdated", f"npm:{real}@^5.0.0", True),
                                        ("removed", "^4.0.0", True), ("pointed elsewhere", "npm:baz@^4.0.0", True)):
                    with self.subTest(form=form, case=case, name=name):
                        rows = drift(lockname, lock, {name: spec})
                        self.assertEqual([n for n, _ in rows], [name] if bad else [])
                        self.assertNotIn("no entry", str(rows))

    def test_yarn_alias_does_not_satisfy_the_plain_package_of_the_same_name(self):
        lock = 'foo@^1.0.0:\n  version "1.0.0"\n\n"foo@npm:foo-fork@^2.0.0":\n  version "2.0.0"\n'
        self.assertEqual([n for n, _ in drift("yarn.lock", lock, {"foo": "^2.0.0"})], ["foo"])
        self.assertEqual(drift("yarn.lock", lock, {"foo": "npm:foo-fork@^2.0.0"}), [])
        self.assertEqual(drift("yarn.lock", lock, {"foo": "^1.0.0"}), [])

    def test_npm_range_without_a_name_means_the_package_of_the_key(self):
        lock = '"foo@npm:^1.0.0":\n  version: 1.2.0\n  resolution: "foo@npm:1.2.0"\n'
        self.assertEqual(drift("yarn.lock", lock, {"foo": "npm:^1.0.0"}), [])
        self.assertEqual([n for n, _ in drift("yarn.lock", lock, {"foo": "npm:^2.0.0"})], ["foo"])

    def test_yarn_entries_of_another_protocol_only_have_to_exist(self):
        git = "git+https://example.com/foo.git#abc"
        self.assertEqual(drift("yarn.lock", f'"foo@{git}":\n  version "1.0.0"\n', {"foo": git}), [])
        ws = '"@acme/a@workspace:*, @acme/a@workspace:packages/a":\n  version: 0.0.0-use.local\n'
        self.assertEqual(drift("yarn.lock", ws, {"@acme/a": "workspace:*"}), [])
        self.assertEqual([n for n, _ in drift("yarn.lock", ws, {"gone": "workspace:*"})], ["gone"])
        patched = '"foo@npm:^1.0.0":\n  version: 1.2.0\n\n"foo@patch:foo@npm%3A1.2.0#x.patch":\n  version: 1.2.0\n'
        self.assertEqual([n for n, _ in drift("yarn.lock", patched, {"foo": "^2.0.0"})], ["foo"])

    def test_yarn_bare_word_is_a_tag_or_an_alias_as_the_resolution_says(self):
        def lock(real):
            return f'__metadata:\n  version: 8\n\n"foo@npm:{real[0]}":\n  version: 1.2.0\n  resolution: "{real[1]}@npm:1.2.0"\n'
        self.assertEqual(drift("yarn.lock", lock(("latest", "foo")), {"foo": "npm:^1.0.0"}), [])
        self.assertEqual(drift("yarn.lock", lock(("bar", "bar")), {"foo": "npm:bar"}), [])
        self.assertEqual(drift("yarn.lock", '"foo@npm:bar":\n  version "1.2.0"\n', {"foo": "npm:bar"}), [])


def found(files):
    """Drift notes of a temporary tree holding files ({path: text or JSON object})."""
    with tempfile.TemporaryDirectory() as t:
        for rel, text in files.items():
            p = Path(t, rel)
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text if isinstance(text, str) else json.dumps(text), encoding="utf-8")
        return [r["note"] for r in D.collect(t, list(files), datetime.date(2026, 12, 28))[1] if r["status"] == "drift"]


def npm(deps, **entries):
    """package-lock v3 made for deps, with one top-level entry `ui`."""
    return {"package-lock.json": {"lockfileVersion": 3, "packages": {"": {"dependencies": deps}, "node_modules/ui": entries}}}


BERRY = '__metadata:\n  version: 8\n\n'
GIT = "git+https://example.com/ui.git"


def stale_kinds():
    """{kind: (the spec the lock was made for, lock files)} for every lock entry kind without a comparable version."""
    p9 = "lockfileVersion: '9.0'\n\nimporters:\n\n  .:\n    dependencies:\n      ui:\n        specifier: %s\n        version: %s\n"
    out = {f"pnpm9 {v}": (s, {"pnpm-lock.yaml": p9 % (s, v)}) for s, v in (("link:../ui", "link:../ui"), ("file:../ui", "file:../ui"), (GIT, "https://codeload.example.com/ui/tar.gz/abc"))}
    out["pnpm5 specifiers"] = (GIT, {"pnpm-lock.yaml": "lockfileVersion: 5.4\n\nspecifiers:\n  ui: %s\n\ndependencies:\n  ui: example.com/o/ui/abc\n" % GIT})
    for proto in ("workspace:*", "portal:../ui"):
        out["berry " + proto] = (proto, {"yarn.lock": BERRY + '"ui@%s":\n  version: 0.0.0-use.local\n' % proto})
    out["npm1 git"] = ("git+ssh://git@example.com/ui.git#abc", {"package-lock.json": {"lockfileVersion": 1, "dependencies": {"ui": {"version": "git+ssh://git@example.com/ui.git#abc"}}}})
    out["npm1 file"] = ("file:../ui", {"package-lock.json": {"lockfileVersion": 1, "dependencies": {"ui": {"version": "file:../ui"}}}})
    out["npm3 stub"] = ("^1.0.0", npm({"ui": "^1.0.0"}, optional=True, peer=True))
    out["npm3 link without a member"] = ("file:../ui", npm({"ui": "file:../ui"}, link=True, resolved="../ui"))
    return out


class WithoutAVersion(unittest.TestCase):
    def test_in_step_only_with_the_text_it_was_made_for(self):
        for kind, (spec, lock) in stale_kinds().items():
            with self.subTest(kind=kind):
                self.assertEqual(found({"package.json": {"dependencies": {"ui": spec}}, **lock}), [])
                got = found({"package.json": {"dependencies": {"ui": "^2.0.0"}}, **lock})
                self.assertEqual(len(got), 1, got)
                self.assertIn("manifest requires ^2.0.0 but the lockfile", got[0])

    def test_versioned_entries_of_another_protocol_are_compared(self):
        for lock in ({"yarn.lock": 'ui@%s:\n  version "1.0.0"\n' % GIT}, {"yarn.lock": BERRY + '"ui@patch:ui@npm%3A1.0.0#./p.patch":\n  version: 1.0.0\n'},
                     {"pnpm-lock.yaml": "lockfileVersion: 5.4\n\ndependencies:\n  ui: registry.npmjs.org/ui/1.0.0\n"},
                     {"package-lock.json": {"lockfileVersion": 3, "packages": {"": {}, "packages/ui": {"version": "1.0.0"}, "node_modules/ui": {"link": True, "resolved": "packages/ui"}}}}):
            with self.subTest(lock=lock):
                self.assertEqual(found({"package.json": {"dependencies": {"ui": "^1.0.0"}}, **lock}), [])
                self.assertEqual(found({"package.json": {"dependencies": {"ui": "^2.0.0"}}, **lock}), ["manifest requires ^2.0.0 but the lockfile pins 1.0.0; re-lock"])

    def test_a_lock_that_does_not_say_is_not_judged(self):
        for lock in ({"package-lock.json": {"lockfileVersion": 1, "dependencies": {"ui": {}}}}, {"pnpm-lock.yaml": "dependencies:\n  ui: link:../ui\n"}):
            self.assertEqual(found({"package.json": {"dependencies": {"ui": "^2.0.0"}}, **lock}), [], lock)

    def test_tag_of_the_key_itself(self):
        for tag in ("latest", "next", "beta"):
            lock = {"yarn.lock": BERRY + '"ui@npm:%s":\n  version: 1.0.0\n  resolution: "ui@npm:1.0.0"\n' % tag}
            self.assertEqual(found({"package.json": {"dependencies": {"ui": "npm:" + tag}}, **lock}), [], tag)
            lock = npm({"ui": "npm:" + tag}, version="1.0.0")
            self.assertEqual(found({"package.json": {"dependencies": {"ui": "npm:" + tag}}, **lock}), [], tag)

    def test_workspace_member_alias_in_range(self):
        files = {"package.json": {"workspaces": ["packages/*"]}, "packages/a/package.json": {"dependencies": {"ui": "npm:@acme/ui@^2.0.0"}},
                 "package-lock.json": {"lockfileVersion": 3, "packages": {"": {}, "packages/a": {"name": "a"}, "node_modules/ui": {"name": "@acme/ui", "version": "2.0.0"}}}}
        self.assertEqual(found(files), [])


if __name__ == "__main__":
    unittest.main()
