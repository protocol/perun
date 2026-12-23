#!/usr/bin/env python3
"""Email, phone and date-of-birth names in perun.{js,py,go}.log-sensitive (CWE-532), with look-alike names that must stay clean.

`ruleid` marks the next line as a required finding; every other line must stay clean. All names are fictional. The check needs
semgrep: it prints SKIP and exits 0 without it, unless REQUIRE_SEMGREP=1.
"""
# semgrep-live-test
import json, os, shutil, subprocess, sys, tempfile

RULES = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".claude", "skills", "deep-code-review", "templates", "semgrep-taint", "logging.yml")
CASES = {
    "a.js": """// ruleid
console.log("signup", user.email);
// ruleid
logger.info({ contact: customer.phoneNumber });
// ruleid
logger.debug(`born ${patient.dateOfBirth}`);
// ruleid
log.info("to", userEmail);
logger.info("template", emailTemplate);
logger.info("sent", mask(user.email));
logger.info("flag", user.hasEmail);
logger.info("device", headphone);
logger.info("own", process.env.SUPPORT_EMAIL);
logger.info({ contact: maskedEmail });
""",
    "a.py": """# ruleid
logger.info("login %s", user.email)
# ruleid
logging.warning(f"sms failed for {phone_number}")
# ruleid
log.debug("dob %s", dob)
logger.info("backend %s", settings.EMAIL_BACKEND)
logger.info("errors %d", phone_errors)
logger.info("count %d", num_emails)
logger.info("sent %s", send_email)
logger.info("own %s", settings.DEFAULT_FROM_EMAIL)
logger.info("sms to %s", masked_phone)
""",
    "a.go": """package a

func f() {
	// ruleid
	log.Printf("signup %s", u.Email)
	// ruleid
	slog.Info("otp", "to", req.Phone)
	// ruleid
	log.Printf("born %s", u.DateOfBirth)
	// ruleid
	log.Println("to", customerEmail)
	slog.Info("mail", "provider", cfg.EmailProvider)
	log.Printf("mic %s", microphone)
	log.Println("flag", u.HasEmail)
	log.Println("masked", maskedEmail, supportEmail)
}
""",
}

if not shutil.which("semgrep"):
    if os.environ.get("REQUIRE_SEMGREP") == "1":
        sys.exit("FAIL: semgrep not installed but REQUIRE_SEMGREP=1")
    print("SKIP: semgrep not installed")
    sys.exit(0)
with tempfile.TemporaryDirectory() as d:
    for name, body in CASES.items():
        with open(os.path.join(d, name), "w") as f:
            f.write(body)
    run = subprocess.run(["semgrep", "--config", RULES, "--metrics=off", "--disable-version-check", "--json", "--quiet", "--", *CASES],
                         capture_output=True, text=True, env=dict(os.environ, HOME=d, SEMGREP_USER_HOME=d), cwd=d)
    result = json.loads(run.stdout)
assert not result["errors"], result["errors"]
for name, body in CASES.items():
    want = {i + 2 for i, line in enumerate(body.splitlines()) if line.strip() in ("// ruleid", "# ruleid")}
    got = {r["start"]["line"] for r in result["results"] if r["path"] == name and r["check_id"].endswith("log-sensitive")}
    assert got == want, (name, "unexpected", sorted(got - want), "missed", sorted(want - got))
print("semgrep-log-pii: ok")
