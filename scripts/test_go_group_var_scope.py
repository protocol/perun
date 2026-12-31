"""cost_limit_map.py: a Go group variable means the one of its own function, not a same-named one elsewhere in the file."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / ".claude/skills/deep-code-review/scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import cost_limit_map as C  # noqa: E402
from test_cost_limit_map import write  # noqa: E402

H = "func ExportA(c *gin.Context) {\n}\n\nfunc ExportB(c *gin.Context) {\n}\n"
ADMIN = "func admin(r *gin.Engine) {\n\tg := r.Group(\"/admin\")\n\tg.Use(RateLimit())\n\tg.GET(\"/export\", ExportA)\n}\n"


def rows(files):
    """(route, rule) of every row for a temporary tree holding files."""
    with tempfile.TemporaryDirectory() as t:
        write(t, files)
        return [(m.split("(")[0].strip() if r == "missing-cost-limit" else ln, r) for _, ln, r, m in C.analyze(t)[0]]


class GroupVariableScope(unittest.TestCase):
    def limited(self, body):
        """Line numbers of handlers in r.go, by rule, for package main + body + the two handlers."""
        src = "package main\n\n" + body + "\n" + H
        with tempfile.TemporaryDirectory() as t:
            write(t, {"r.go": src})
            line = {n: src[:src.index("func " + n)].count("\n") + 1 for n in ("ExportA", "ExportB")}
            got = {(ln, r) for _, ln, r, _ in C.analyze(t)[0]}
            return {n: (ln, "cost-limit-evidence") in got for n, ln in line.items()}

    def test_same_name_in_another_function_is_another_group(self):
        public = "func public(r *gin.Engine) {\n\tg := r.Group(\"/public\")\n\tg.GET(\"/export\", ExportB)\n}\n"
        for body in (ADMIN + "\n" + public, public + "\n" + ADMIN, ADMIN + "\n" + public.replace("g := r.Group(\"/public\")", "var g = r.Group(\"/public\")")):
            with self.subTest(body=body):
                self.assertEqual(self.limited(body), {"ExportA": True, "ExportB": False})

    def test_sub_group_in_the_same_function_is_covered(self):
        body = ADMIN.replace("g.GET(\"/export\", ExportA)", "x := g.Group(\"/x\")\n\tx.GET(\"/export\", ExportA)") + "\nfunc public(r *gin.Engine) {\n\tx := r.Group(\"/public\")\n\tx.GET(\"/export\", ExportB)\n}\n"
        self.assertEqual(self.limited(body), {"ExportA": True, "ExportB": False})

    def test_package_level_group_variable_is_covered_in_other_functions(self):
        body = ("var api *gin.RouterGroup\n\nfunc setup(r *gin.Engine) {\n\tapi = r.Group(\"/api\")\n\tapi.Use(RateLimit())\n}\n\n"
                "func routes() {\n\tapi.GET(\"/a/export\", ExportA)\n\tapi.GET(\"/b/export\", ExportB)\n}\n")
        self.assertEqual(self.limited(body), {"ExportA": True, "ExportB": True})

    def test_handler_in_another_file_is_covered_by_its_group(self):
        got = rows({"zz/x.go": "package zz\n\nvar rateLimit = 5\n", "h/h.go": "package h\n\n" + H, "r.go": "package main\n\n" + ADMIN.replace("ExportA", "h.ExportA") + "\nfunc public(r *gin.Engine) {\n\tg := r.Group(\"/public\")\n\tg.GET(\"/export\", h.ExportB)\n}\n"})
        self.assertEqual([r for _, r in got].count("missing-cost-limit"), 1)
        self.assertIn(("1 costly route with no limit code of their own found: GET /public/export", "missing-cost-limit"), got)

    def test_a_helper_also_called_with_an_open_group_is_not_covered(self):
        body = ("func admin(r *gin.Engine) {\n\tg := r.Group(\"/admin\")\n\tg.Use(RateLimit())\n\tg.GET(\"/b/export\", ExportB)\n\tmount(g)\n}\n\n"
                "func public(r *gin.Engine) {\n\topen := r.Group(\"/public\")\n\tmount(open)\n}\n\n"
                "func mount(rg *gin.RouterGroup) {\n\trg.GET(\"/export\", ExportA)\n}\n")
        self.assertEqual(self.limited(body), {"ExportA": False, "ExportB": True})

    def test_a_method_named_like_a_call_into_another_package_is_not_covered(self):
        body = ADMIN.replace("ExportA)", "ExportB)\n\tmetrics.Register(g)") + "\nfunc (s *S) Register(rg *gin.RouterGroup) {\n\trg.GET(\"/export\", ExportA)\n}\n"
        self.assertEqual(self.limited(body), {"ExportA": False, "ExportB": True})

    def test_helper_that_never_gets_the_group_is_not_covered(self):
        body = ADMIN.replace("ExportA", "ExportB") + "\nfunc register(g *gin.RouterGroup) {\n\tg.GET(\"/export\", ExportA)\n}\n"
        self.assertEqual(self.limited(body), {"ExportA": False, "ExportB": True})

    def test_router_wide_use_still_covers_both(self):
        body = "func routes(r *gin.Engine) {\n\tr.Use(RateLimit())\n\tg := r.Group(\"/a\")\n\tg.GET(\"/export\", ExportA)\n}\n\nfunc public(r *gin.Engine) {\n\tg := r.Group(\"/public\")\n\tg.GET(\"/export\", ExportB)\n}\n"
        self.assertEqual(self.limited(body), {"ExportA": True, "ExportB": True})


if __name__ == "__main__":
    unittest.main()
