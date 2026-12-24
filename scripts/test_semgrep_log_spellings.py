#!/usr/bin/env python3
"""The usual spellings of an email, phone or date-of-birth name in perun.{js,py,go}.log-sensitive (CWE-532): prefixed and
exported field names, optional members, string keys and .get("..."), with healthy files that must give no row.

`ruleid` marks the next line as a required finding; every other line must stay clean. All names are fictional. The check needs
semgrep: it prints SKIP and exits 0 without it, unless REQUIRE_SEMGREP=1.
"""
# semgrep-live-test
import json, os, shutil, subprocess, sys, tempfile

RULES = os.environ.get("RULES") or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".claude", "skills", "deep-code-review", "templates", "semgrep-taint", "logging.yml")
# one seed per spelling, each written as its own log call
BAD = {
    "bad.js": ["user?.email", 'user["email"]', "user?.['phone']", "emailAddress", "user.emailAddress", "userEmailAddresses",
               "CustomerEmail", "order.customer?.Email", "user!.email", 'req.body["email"]', 'form.get("email")',
               'user["profile"]["phoneNumber"]', "data.user?.dateOfBirth", "process.env.ALLOWED_EMAILS"],
    "bad.py": ['user["email"]', "user['phone_number']", 'user.get("email")', 'request.form.get("email", "")', "CustomerEmail",
               "user.email_address", 'order["customer"]["email"]', 'payload.get("customerEmail")', "settings.ALLOWED_EMAILS"],
    "bad.go": ["order.CustomerEmail", "u.EmailAddress", "CustomerPhone", 'claims["email"]', 'r.URL.Query().Get("email")',
               "req.User.DateOfBirth", "ALLOWED_EMAILS"],
}
# healthy files: flags, counts, templates, states, message texts, masked and hashed values
CLEAN = {
    "flags.js": ["emailSent", "user?.emailVerified", "isEmailValid", "phoneRequired", "user.requireEmail", 'flags["hasEmail"]', "errMissingEmail", "requiredEmail", "allowEmail", "skipPhone"],
    "counts.js": ["emailCount", "stats?.emailCount", 'totals["numEmails"]', 'counts.get("phoneCount")'],
    "templates.js": ["emailTemplate", "EmailTemplate", 'config["emailTemplate"]', "emailAddressForm", 'headers.get("x-email-state")'],
    "text.js": ['"email sent"', "`no phone for account ${accountId}`", '"invalid email address"', 't("email")'],
    "masked.js": ["maskedEmail", "user.hashedEmail", 'maskEmail(user?.["email"])', "hash(user.emailAddress)", "maskedCustomerEmail",
                  'row["redacted_email"]'],
    "flags.py": ["email_sent", 'user["email_verified"]', 'opts.get("require_email")', "is_email_valid", "state.phone_required", "enable_email", "disable_phone"],
    "templates.py": ["email_template", 'cfg["email_backend"]', 'counts.get("email_count")', '"email address missing"',
                     'mask(user["email"])', 'user["hashed_email"]'],
    "flags.go": ["emailSent", "u.EmailVerified", "cfg.EmailTemplate", "u.PhoneRequired", "stats.EmailCount", "u.IsEmailValid", "ErrInvalidEmail", "auth.ErrMissingPhone"],
    "text.go": ['"email queued"', 'opts["email_state"]', "cfg.SupportEmailAddress", 'q.Get("email_count")'],
    "masked.go": ["maskedEmail", "u.HashedEmail", "mask(u.Email)", 'hash(m["phone"])', "row.MaskedCustomerEmail"],
}
CALL = {"js": "console.log('v', %s);", "py": 'logger.info("v %%s", %s)', "go": '\tlog.Println("v", %s)'}


def source(name, args, marked):
    ext = name.rsplit(".", 1)[1]
    mark = ("# ruleid" if ext == "py" else "// ruleid") if marked else ""
    lines = ([mark, CALL[ext] % a] if marked else [CALL[ext] % a] for a in args)
    body = "\n".join(line for pair in lines for line in pair)
    return "package a\n\nfunc f() {\n%s\n}\n" % body if ext == "go" else body + "\n"


if not shutil.which("semgrep"):
    if os.environ.get("REQUIRE_SEMGREP") == "1":
        sys.exit("FAIL: semgrep not installed but REQUIRE_SEMGREP=1")
    print("SKIP: semgrep not installed")
    sys.exit(0)
files = {n: source(n, a, True) for n, a in BAD.items()}
files.update({n: source(n, a, False) for n, a in CLEAN.items()})
with tempfile.TemporaryDirectory() as d:
    for name, body in files.items():
        with open(os.path.join(d, name), "w") as f:
            f.write(body)
    env = dict(os.environ, HOME=d, SEMGREP_USER_HOME=d, SEMGREP_LOG_FILE=os.path.join(d, "semgrep.log"),
               SEMGREP_SETTINGS_FILE=os.path.join(d, "settings.yml"))
    run = subprocess.run(["semgrep", "--config", RULES, "--metrics=off", "--disable-version-check", "--json", "--quiet", "-j", "2",
                          "--", *files], capture_output=True, text=True, env=env, cwd=d)
    result = json.loads(run.stdout)
assert not result["errors"], result["errors"]
failed = []
for name, body in files.items():
    lines = body.splitlines()
    want = {i + 2 for i, line in enumerate(lines) if line.strip() in ("// ruleid", "# ruleid")}
    got = {r["start"]["line"] for r in result["results"] if r["path"] == name and r["check_id"].endswith("log-sensitive")}
    failed += ["%s: missed %s" % (name, lines[n - 1].strip()) for n in sorted(want - got)]
    failed += ["%s: unexpected %s" % (name, lines[n - 1].strip()) for n in sorted(got - want)]
assert not failed, "\n".join(failed)
print("semgrep-log-spellings: ok")
