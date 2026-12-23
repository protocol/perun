"""route_auth_map.py: a pages/api file whose text shows nothing that could be a served export gives no row,
is counted in the coverage line, and each served shape listed below keeps its row. Fictional fixtures."""
import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / ".claude/skills/deep-code-review/scripts/route_auth_map.py"


def run(files, *flags):
    """(text rows, JSON findings, stderr) of one scan of files: {relative path: text}; with flags, the JSON findings are empty."""
    with tempfile.TemporaryDirectory() as d:
        for rel, text in files.items():
            p = Path(d, rel)
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text)
        r = subprocess.run([sys.executable, "-I", str(SCRIPT), *flags, d], capture_output=True, text=True, check=True, timeout=60)
    out = r.stdout.splitlines()
    return (out, [], r.stderr) if flags else (out[:-1], json.loads(out[-1])["findings"], r.stderr)


class PagesApi(unittest.TestCase):
    def test_a_file_that_serves_nothing_is_no_route(self):
        rows, findings, err = run({
            "src/app/pages/api/api.component.ts": "export class ApiComponent {\n  save() {}\n}\n",
            "src/app/pages/api/api.routes.ts": "export const routes = []\nexport { ApiComponent }\n",
            "src/app/pages/api/api-routing.module.ts": "@NgModule({ imports: [RouterModule.forChild(routes)], exports: [RouterModule] })\nexport class ApiRoutingModule {}\n",
        })
        self.assertEqual((rows, findings), ([], []))
        self.assertIn("; 3 pages/api file(s) with no served export have no row: src/app/pages/api/api-routing.module.ts "
                      "src/app/pages/api/api.component.ts src/app/pages/api/api.routes.ts\n", err)

    def test_the_line_names_three_files_and_privileged_shows_it(self):
        files = {"pages/api/%s.ts" % n: "export class C {}\n" for n in "abcd"}
        for flags in ((), ("--privileged",)):
            self.assertIn(": pages/api/a.ts pages/api/b.ts pages/api/c.ts ...\n", run(files, *flags)[2])

    def test_a_file_another_reader_gave_a_row_is_not_counted(self):
        rows, _, err = run({"pages/api/a.ts": "import { Controller, Post } from '@nestjs/common'\n@Controller('a')\nclass A {\n  @Post()\n  save() {}\n}\n"})
        self.assertEqual(len(rows), 1, rows)
        self.assertNotIn("pages/api file(s)", err)

    def test_a_second_scan_starts_empty(self):
        spec = importlib.util.spec_from_file_location("route_auth_map_under_test", SCRIPT)
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        with tempfile.TemporaryDirectory() as d:
            Path(d, "pages/api").mkdir(parents=True)
            Path(d, "pages/api/a.ts").write_text("export class C {}\n")
            m.scan(d)
            self.assertEqual(m.DROPPED, {"pages/api/a.ts"})
            Path(d, "pages/api/a.ts").unlink()
            m.scan(d)
            self.assertEqual(m.DROPPED, set())

    def test_an_export_that_masking_hides_keeps_its_row(self):
        handler = "const h = async (req, res) => {\n  %s\n}\nexport default h"
        hidden = [r"""s.replace(/^```(?:json)?/, "")""", r"s.replace(/`/g, '')", r"s.replace(/[/*]+/g, '-')",
                  "const html = `<p>${a\n    ? `<a href=https://example.com/${a}>open</a>`\n    : ''}</p>`",
                  "const html = `<p>${a\n    ? `<p>Here's the link</p>`\n    : ''}</p>`"]
        self.assert_rows([handler % h for h in hidden])

    def test_a_long_run_of_open_name_lists_is_quick(self):
        run({"pages/api/long.ts": "export { a " * 32000})  # run() times out; this took minutes when a list ran past the next `export`

    def test_every_served_shape_stays(self):
        shapes = ["export default function h() {}", "function h() {}\nexport default h", "function h() {}; export default h",
                  "function h() {}\nexport { h as default }", 'export { default } from "./impl"', 'export * from "./impl"',
                  "module.exports = () => {}", "exports.default = () => {}", 'exports["default"] = () => {}', "export = handler",
                  "export async function ALL() {}", "export const { GET, POST } = handlers", "const h = 1\nexport { h as POST }",
                  "export async function post() {}", "export const del = async () => {}", 'export { h as "default" }',
                  'module["exports"] = h', 'Object.defineProperty(exports, "default", { get: () => h })',
                  "export const prerender = false, POST = async () => {}", "export { post }", "export /* handler */ default h",
                  "export let POST = h", "export var PUT = h", "export const HEAD = h", "export const OPTIONS = h",
                  "export const { handlers: { GET } } = auth",
                  "export async function action({ request }) {}", "export const loader = async () => {}",  # React Router API routes
                  "export const [GET, POST] = handlers", "export const { a: { b }, GET } = handlers"]
        shapes += ["export const a = 1, %s = h" % v for v in ("GET", "HEAD", "PUT", "ALL")] + ["export let a = 1, POST: Handler = h"]
        shapes += ["export const %s = async () => {}" % v for v in ("GET", "POST", "PUT", "PATCH", "DELETE", "ALL")]
        self.assert_rows(shapes)

    def assert_rows(self, shapes):
        rows = run({"pages/api/s%d.ts" % i: s + "\n" for i, s in enumerate(shapes)})[0]
        for i, shape in enumerate(shapes):
            with self.subTest(shape):
                self.assertTrue(any(r.startswith("pages/api/s%d.ts:" % i) for r in rows), rows)


if __name__ == "__main__":
    unittest.main()
