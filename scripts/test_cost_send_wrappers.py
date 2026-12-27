#!/usr/bin/env python3
"""Costly calls the cost-limit map lists (send wrappers, bot messages, NestJS file interceptors without a size limit), and the
import forms whose row must stay what it was before those names were added. Writes only under a temporary directory."""
import os, subprocess, sys, tempfile, unittest

SK = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".claude/skills/deep-code-review/scripts")


def rows(tool, files):
    """(file, line, rule, message) rows of tool (a script name in SK) over a throwaway tree holding `files`."""
    with tempfile.TemporaryDirectory() as d:
        for rel, text in files.items():
            p = os.path.join(d, rel)
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p, "w") as f:
                f.write(text)
        out = subprocess.run([sys.executable, "-I", os.path.join(SK, tool), d], capture_output=True, text=True, check=True, timeout=60).stdout
    return [tuple(x.split("\t")) for x in out.splitlines()]


def nest(body):
    """A NestJS controller with one POST handler holding `body`."""
    return {"src/a.controller.ts": "@Controller('a')\nexport class A {\n  @Post()\n" + body + "\n}\n"}


class CostNames(unittest.TestCase):
    def kinds(self, body):
        return [r[3].split(" endpoint")[0] for r in rows("cost_limit_map.py", nest(body)) if r[2] == "missing-cost-limit"]

    def test_send_wrappers_and_bot_messages(self):
        for call, kind in (("this.emailService.sendEmail(dto)", "send"), ("this.smsService.sendSms(dto)", "send"),
                           ("sendVerificationEmail(dto.to)", "send"), ("this.telegramService.sendMessage(id, text)", "send"),
                           ("this.bot.telegram.sendMessage(id, text)", "send"), ("slack.chat.sendMessage(dto)", "send")):
            with self.subTest(call=call):
                self.assertEqual(self.kinds("  m(@Body() dto) { return " + call + " }"), [kind])
        for call in ("this.chat.sendMessage(dto)", "this.socket.sendMessage(dto)", "this.mail.resendEmailStatus"):
            with self.subTest(call=call):
                self.assertEqual(self.kinds("  m(@Body() dto) { return " + call + " }"), [])

    def test_file_interceptor_without_a_size_limit(self):
        h = "  @UseInterceptors(%s)\n  up(@UploadedFile() file) { return this.s.save(file) }"
        for dec in ("FileInterceptor('file', { dest: './u' })", "FilesInterceptor('files')", "AnyFilesInterceptor()",
                    "FileInterceptor('file', { limits: { files: 1 } })"):
            with self.subTest(dec=dec):
                self.assertEqual(self.kinds(h % dec), ["upload"])
        for dec in ("FileInterceptor('file', { limits: { fileSize: 1024 } })",
                    "FilesInterceptor('files', 3, {\n    limits: { fileSize: MAX },\n  })"):
            with self.subTest(dec=dec):
                self.assertEqual(self.kinds(h % dec), [])

    def test_a_used_name_from_a_limiter_module_is_no_limit(self):
        send = 'app.post("/contact", async (req, res) => { await sendMail(req.body); res.end() })\n'
        for name, files in {
            "helper on this route": {"a.js": 'import { getClientIp } from "@/lib/rate-limit"\n' + send.replace("sendMail(req.body)", "sendMail(getClientIp(req))")},
            "default used elsewhere": {"a.js": 'import guard from "./rate-limit"\napp.get("/health", guard, h)\n' + send},
            "python": {"a.py": 'from app.rate_limit import redis_pool\n@app.post("/contact")\ndef contact(b: dict):\n    redis_pool.ping()\n    send_mail(b)\n'},
        }.items():
            with self.subTest(name=name):
                self.assertEqual([r[2] for r in rows("cost_limit_map.py", files)], ["missing-cost-limit"])


SEND = 'app.post("/contact", %sasync (req, res) => { await sendMail(req.body) })\n'
GO = ('package main\nimport (\n\t"net/http"\n\t"github.com/go-chi/chi/v5"\n\t%s\n)\nfunc main() {\n\tr := chi.NewRouter()\n\t%s\n\tr.Post("/contact", contact)\n}\n'
      'func contact(w http.ResponseWriter, r *http.Request) {\n\tsmtp.SendMail("a", nil, "b", nil, nil)\n}\n')
FORMS = {
    "Go alias": {"main.go": GO % ('rl "example.com/app/internal/ratelimit"', "r.Use(rl.Middleware())")},
    "Go package path": {"main.go": GO % ('"example.com/ratelimit/guard"', "r.Use(guard.New(5))")},
    "Java annotation": {"A.java": 'import com.example.ratelimit.Guarded;\nimport org.springframework.web.bind.annotation.*;\n@RestController\nclass A {\n  @Guarded(5)\n'
                        '  @PostMapping("/contact")\n  public void contact(@RequestBody B b) {\n    mailer.send(b);\n  }\n}\n'},
    "require list": {"a.js": 'const express = require("express"), guard = require("express-rate-limit")\nconst app = express()\napp.use(guard({ max: 5 }))\n' + SEND % ""},
    "require .default": {"a.js": 'const guard = require("./rate-limit").default\n' + SEND % "guard, "},
    "multi-line require": {"a.js": 'const {\n  guard,\n} = require("./rate-limit")\n' + SEND % "guard, "},
    "re-export": {"m.js": 'export { default as guard } from "express-rate-limit"\n', "a.js": 'import { guard } from "./m"\n' + SEND % "guard(), "},
}


class ImportForms(unittest.TestCase):
    def rules(self, files):
        return [r[2] for r in rows("cost_limit_map.py", {"package.json": "{}", **files}) if "with no limit code of their own" not in r[3]]  # the added package row is pinned in test_cost_limit_map.py

    def test_a_limiter_bound_by_any_of_these_forms_stays_evidence(self):
        for name, files in FORMS.items():
            with self.subTest(form=name):
                self.assertEqual(self.rules(files), ["cost-limit-evidence"])

    def test_an_import_that_only_names_a_limiter_module_is_not_evidence(self):
        src = ('import { getClientIp } from "@/lib/rate-limit"\nimport { sendMail } from "@/lib/mail"\nexport async function POST(req: Request) {\n'
               "  const ip = getClientIp(req)\n  const body = await req.json()\n  await sendMail({ ip, body })\n  return Response.json({ ok: true })\n}\n")
        self.assertEqual(self.rules({"app/api/contact/route.ts": src}), ["missing-cost-limit"])


if __name__ == "__main__":
    unittest.main()
