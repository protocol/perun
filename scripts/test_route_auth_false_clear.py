#!/usr/bin/env python3
"""route_auth_map.py must not read an open route as protected (captcha checks, logging guards, unknown helpers, imported wrappers)."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / ".claude" / "skills" / "deep-code-review" / "scripts"
SCRIPT = SCRIPTS / "route_auth_map.py"


def write(root, files):
    for rel, text in files.items():
        p = Path(root) / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")


def rows(files, *flags):
    """The output rows of route_auth_map.py over a temporary tree (the JSON summary line left out)."""
    with tempfile.TemporaryDirectory() as t:
        write(t, files)
        r = subprocess.run([sys.executable, "-I", str(SCRIPT), *flags, t], capture_output=True, text=True, check=True)
    return [x for x in r.stdout.splitlines() if not x.startswith("{")]


def post(body):
    return {"a.js": 'app.post("/x", async (req, res) => {\n  %s;\n  await db.item.create({ data: req.body });\n});\n' % body}


def nest(guard):
    return {"a.controller.ts": "@Controller('things')\nexport class Things {\n  @UseGuards(%s)\n  @Post()\n  create() { return 1; }\n}\n" % guard}


class FalseClear(unittest.TestCase):
    def one(self, files, sev, *needles):
        out = rows(files)
        self.assertEqual(len(out), 1, out)
        self.assertIn(": %s: " % sev, out[0])
        for n in needles:
            self.assertIn(n, out[0])

    def test_captcha_and_other_non_sign_in_checks_are_high(self):
        for call in ("verifyCaptcha(req)", "verifyRecaptcha(req)", "verify_turnstile(req)", "captcha.verify(req.body.token)",
                     "this.captchaService.verify(req.body.token)", "turnstileClient.verify(req.body.token)", "reCAPTCHA.verify(req.body.token)",
                     "new Turnstile(key).verify(req.body.token)", "this.captchaService\n    .verify(req.body.token)", "captchaClient.verifyToken(req.body.token)", "this.logger.verify(req)",
                     "verifyLogger(req)", "verifyCache(req)", "verifyFeatureFlag(req)", "verifyWebhookPayload(req)"):
            with self.subTest(call):
                self.one(post("await " + call), "HIGH", "auth=none")

    def test_a_captcha_middleware_is_not_sign_in(self):
        for name in ("captcha.verify", "reCAPTCHA.verify"):
            with self.subTest(name):
                self.one({"a.js": 'app.post("/x", %s, async (req, res) => {\n  await db.item.create({ data: req.body });\n});\n' % name}, "HIGH", "auth=none")

    def test_sign_in_checks_stay_protected(self):
        for call in ("verifyUser(req)", "verifyAdmin(req)", "verifyToken(req)", "verifyJwt(req)", "verifySession(req)", "verifyOwner(req)",
                     "verifyApiKey(req)", "verifyLogin(req)", "verifySignature(req)", "verify(req.headers.authorization, secret)",
                     "jwtService.verifyAsync(req.headers.authorization)", "stripe.webhooks.constructEvent(req.body, sig, key)",
                     "this.authService.verify(req.body.token)", "catalog.verify(req.body.token)"):
            with self.subTest(call):
                self.one(post("await " + call), "INFO")

    def test_unknown_verify_is_a_lead_never_high_never_silent(self):
        self.one(post("await verifyFoo(req)"), "MED", "POST /x auth=verifyFoo", "a.js:1")

    def test_an_unknown_check_does_not_hide_a_known_one(self):
        self.one(post("await verifyFoo(req);\n  await getSession(req)"), "INFO", "auth=getSession")

    def test_guards(self):
        self.one(nest("LoggingGuard"), "HIGH", "auth=none")
        self.one(nest("FeatureFlagGuard"), "HIGH", "auth=none")
        for g in ("JwtGuard", "AdminGuard", "SessionGuard", "AuthGuard", "AuthGuard('jwt')", "LoggingGuard, AuthGuard", "FooGuard, JwtGuard"):
            with self.subTest(g):
                self.one(nest(g), "INFO")
        self.one(nest("FooGuard"), "MED", "FooGuard")
        self.one(nest("OidcEnabledGuard"), "MED", "OidcEnabledGuard")
        self.one(nest("AvailabilityGuard"), "MED", "AvailabilityGuard")

    def test_an_unknown_check_in_middleware_is_a_lead(self):
        files = {"middleware.ts": 'export async function middleware(req) {\n  await verifyFoo(req);\n}\nexport const config = { matcher: "/api/:path*" };\n',
                 "app/api/a/route.ts": "export async function POST(req) { return db.a.create(await req.json()); }\n"}
        self.one(files, "MED", "POST /api/a auth=verifyFoo")

    def test_health_gives_no_row_and_a_read_by_id_is_a_lead(self):
        out = rows({"a.js": 'app.get("/health", (req, res) => res.send("ok"));\n'
                            'app.get("/users/:id/export", async (req, res) => res.json(await db.user.findUnique({ where: { id: req.params.id } })));\n'
                            'app.get("/users/:id/card", async (req, res) => res.json(await db.user.findUnique({ where: { id: req.params.id } })));\n'})
        med = [x for x in out if ": MED: " in x]
        self.assertEqual(len(med), 1, out)
        self.assertIn("a.js:2: MED: 2 GET handlers", med[0])
        self.assertIn("(first: a.js:2, a.js:3)", med[0])
        self.assertIn("/users/:id/export", med[0])
        self.assertFalse([x for x in out if "/health" in x and ": INFO: " not in x], out)

    def test_python_api_route(self):
        self.one({"m.py": '@router.api_route("/things", methods=["POST"])\nasync def make(t):\n    db.add(t)\n'}, "HIGH", "POST /things")

    def test_inline_server_action(self):
        self.one({"app/page.tsx": 'export default async function Page() {\n  async function remove(form) {\n    "use server";\n    await db.item.delete({ where: { id: form.get("id") } });\n  }\n  return <form action={remove} />;\n}\n'},
                 "HIGH", "ACTION remove")

    def test_the_session_read_by_the_page_does_not_cover_its_inline_action(self):
        self.one({"app/page.tsx": 'export default async function Page() {\n  const s = await getSession();\n  const remove = async (form) => {\n    "use server";\n    await db.item.delete({ where: { id: form.get("id") } });\n  };\n  return <form action={remove} />;\n}\n'},
                 "HIGH", "ACTION remove auth=none")

    def wrapped(self, wrapper):
        return {"app/api/a/route.ts": 'import { %s } from "@/lib/w";\nexport const POST = %s(async (req) => db.a.create({ data: await req.json() }));\n' % (wrapper, wrapper),
                "app/api/b/route.ts": 'import { %s } from "@/lib/w";\nexport const GET = %s(async () => 1);\nexport const DELETE = %s(async () => db.b.deleteMany());\n' % ((wrapper,) * 3),
                "lib/w.ts": "export const %s = (h) => async (req) => { log(req); await getSession(); return h(req); };\n" % wrapper}

    def test_an_imported_wrapper_is_one_high_row_and_clears_nothing(self):
        for w in ("withLog", "withSession"):
            with self.subTest(w):
                self.one(self.wrapped(w), "HIGH", "3 handlers behind imported wrapper %s, not followed: check it once" % w, "(first: app/api/a/route.ts:2, app/api/b/route.ts:2, app/api/b/route.ts:3)")
        self.assertEqual({x.split(": ")[1] for x in rows(self.wrapped("withAuth"))}, {"INFO"})

    def test_wrapper_forms(self):
        for body in ("export default withX(async (req, res) => db.a.create(req.body));\n",
                     "const handler = withX(async (req, res) => db.a.create(req.body));\nexport default handler;\n"):
            with self.subTest(body):
                self.one({"pages/api/a.ts": 'import withX from "@/lib/x";\n' + body}, "HIGH", "behind imported wrapper withX")
        self.one({"app/api/a/route.ts": 'import { withX } from "@/x";\nconst h = withX(async (req) => db.a.create(req.body));\nexport { h as POST };\n'},
                 "HIGH", "behind imported wrapper withX")

    def test_a_wrapper_with_an_unknown_check_inside_stays_high(self):
        self.one({"app/api/a/route.ts": 'import { withX } from "@/x";\nexport const POST = withX(async (req) => { await verifyFoo(req); return db.a.create(req.body); });\n'},
                 "HIGH", "behind imported wrapper withX")

    def test_one_row_per_framework_that_is_not_judged(self):
        out = rows({"k.js": 'const Router = require("@koa/router");\nrouter.del("/k/:id", async (ctx) => db.k.delete());\n',
                    "k2.js": 'const Router = require("@koa/router");\nrouter.del("/j/:id", async (ctx) => db.j.delete());\n',
                    "t.ts": "export const r = router({ rm: publicProcedure.mutation(({ input }) => db.u.delete(input)) });\n",
                    "src/routes/y/+server.ts": "export const DELETE = async ({ params }) => db.u.delete(params.id);\n",
                    "C.cs": '[ApiController] class C { [HttpDelete("u/{id}")] public void Rm(int id) { db.Remove(id); } }\n'})
        un = [x for x in out if ": UNJUDGED: " in x]
        self.assertEqual(sorted(x.split(": ")[2] for x in un), ["ASP.NET controller", "Koa router.del", "SvelteKit", "tRPC mutation"], out)
        self.assertIn("2 files", next(x for x in un if "Koa" in x))

    def test_assert_can_is_an_ownership_check(self):
        out = rows({"a.controller.ts": "@Controller('things')\nexport class Things {\n  constructor(private svc: ThingsService) {}\n  @UseGuards(JwtGuard)\n  @Patch(':id')\n"
                                       "  async update(@Param('id') id: string, @Body() dto: Dto, @Req() req) {\n    await this.svc.assertCanManage(id, req.user);\n    return this.prisma.thing.update({ where: { id }, data: dto });\n  }\n}\n"},
                   "--privileged")
        self.assertIn("OWN-CHECKED", "\n".join(out))
        self.assertIn("class=requester-check", "\n".join(out))

    def test_review_checks_full_reports_the_leads(self):
        env = dict(os.environ, PATH="/usr/bin:/bin")
        with tempfile.TemporaryDirectory() as t:
            write(t, {"a.js": 'app.get("/users/:id/export", async (req, res) => res.json(await db.user.findUnique({ where: { id: req.params.id } })));\n'
                              'app.post("/x", async (req, res) => { await verifyFoo(req); res.send(1); });\n'})
            for a in (["init", "-q"], ["add", "-A"], ["-c", "user.email=jane@example.com", "-c", "user.name=Jane Smith", "commit", "-qm", "fixture"]):
                subprocess.run(["git", "-C", t, *a], check=True, capture_output=True, env=env)
            r = subprocess.run(["bash", str(SCRIPTS / "review_checks.sh"), "--full", "--repo", t], capture_output=True, text=True, env=env)
        got = [x for x in json.loads(r.stdout) if x["tool"] == "route-auth"]
        self.assertEqual(sorted(x["line"] for x in got if x["rule"] == "auth-unproven"), [1, 2], r.stderr)
        self.assertTrue(all(x["message"].startswith("lead: ") for x in got), got)


if __name__ == "__main__":
    unittest.main()
