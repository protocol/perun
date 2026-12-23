#!/usr/bin/env bash
# Tests for templates/perun-review.yml: parses, passes actionlint when installed, trigger and permission
# assertions (least privilege, no pull_request_target, secret only in the read-only job), and that
# install.sh never ships or enables it. Prints PASS/FAIL lines; exits non-zero on any failure.
set -uo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
WF="$ROOT/.claude/skills/deep-code-review/templates/perun-review.yml"
pass=0 fail=0
ok() { if [ "$1" -eq 0 ]; then echo "PASS  $2"; pass=$((pass + 1)); else echo "FAIL  $2"; fail=$((fail + 1)); fi; }

[ -f "$WF" ]; ok $? "template exists"

if command -v actionlint >/dev/null 2>&1; then
  actionlint "$WF"; ok $? "actionlint clean"
elif [ -n "${REQUIRE_ACTIONLINT:-}" ]; then
  echo "FAIL  actionlint required (REQUIRE_ACTIONLINT) but not installed"; fail=$((fail + 1))
else
  echo "SKIP  actionlint not installed"
fi

python3 - "$WF" <<'PY'
import sys, yaml
w = yaml.safe_load(open(sys.argv[1]))
on = w.get(True, w.get("on"))          # YAML 1.1 parses bare `on` as True
jobs = w["jobs"]
def step_of(job, key): return next(s for s in job["steps"] if key in s.get("name", ""))
def run_of(job, key): return step_of(job, key)["run"]
first, model, last = step_of(jobs["review"], "Install"), step_of(jobs["review"], "headless"), step_of(jobs["post"], "Screen again")
download = next(s for s in jobs["post"]["steps"] if "download-artifact" in s.get("uses", ""))
checks = [
    ("the reason of a failed review reaches the post job",
     all('echo "why=$1" >> "$GITHUB_OUTPUT"' in s["run"] for s in (first, model))
     and jobs["review"]["outputs"] == {"why": "".join("${{ steps.%s.outputs.why }}" % s.get("id") for s in (first, model))}
     and last["env"].get("WHY") == "${{ needs.review.outputs.why }}" and last["env"].get("REVIEW_RESULT") == "${{ needs.review.result }}"
     and download.get("continue-on-error") is True),
    ("both jobs know whether the repository is private",
     all(s["env"].get("PRIVATE") == "${{ github.event.repository.private }}" for s in (model, last))),
    ("every step gets what its script reads",
     all("head.sha" in s["env"].get("HEAD_SHA", "") and "base.sha" in s["env"].get("BASE_SHA", "") for s in (first, model, last))
     and "PERUN_KILL" in model["env"].get("PERUN_KILL", "") and "secrets.ANTHROPIC_API_KEY" in model["env"].get("ANTHROPIC_API_KEY", "")
     and {"GH_TOKEN", "REPO", "PR"} <= set(last["env"])),
    ("trigger is only pull_request", set(on) == {"pull_request"}),
    ("top-level permissions empty", w["permissions"] == {}),
    ("review job: contents read only", jobs["review"]["permissions"] == {"contents": "read"}),
    ("post job: pull-requests+checks write, contents read",
     jobs["post"]["permissions"] == {"contents": "read", "pull-requests": "write", "checks": "write"}),
    ("review skips fork PRs", "head.repo.full_name == github.repository" in jobs["review"]["if"]),
    ("post depends on review", jobs["post"]["needs"] == "review"),
    ("jobs have timeouts", all("timeout-minutes" in j for j in jobs.values())),
    ("spend cap env present and passed to CLI",
     "DCR_MAX_BUDGET_USD" in w["env"] and "--max-budget-usd" in str(jobs["review"])),
    ("review tools are read-only", '--allowedTools "Read,Grep,Glob"' in run_of(jobs["review"], "headless")),
    ("review denies shell/edit/web and ignores project settings",
     all(x in run_of(jobs["review"], "headless") for x in ('--disallowedTools "Bash,Write,Edit,WebFetch,WebSearch"', "--setting-sources user"))),
    ("spend cap flag is in the claude step run text", "--max-budget-usd" in run_of(jobs["review"], "headless")),
    ("review checks out PR head with full history and diffs it",
     jobs["review"]["steps"][0]["with"].get("fetch-depth") == 0 and "head.sha" in str(jobs["review"]["steps"][0]["with"])
     and "git diff" in run_of(jobs["review"], "Install")),
    ("CLI install is a separate, pinned, secret-free step",
     "ANTHROPIC_API_KEY" not in str(step_of(jobs["review"], "Install").get("env")) and "@$CLAUDE_CODE_VERSION" in run_of(jobs["review"], "Install")
     and "PIN_ME" in w["env"]["CLAUDE_CODE_VERSION"]),
    ("review reads only the checkout", '"blockReadsOutsideWorkingDirectories":true' in run_of(jobs["review"], "headless")),
    ("review refuses a CLI that cannot do that", "2.1.257" in run_of(jobs["review"], "Install")),
    ("review screens with base scripts before upload",
     'git archive "$BASE_SHA"' in run_of(jobs["review"], "Install") and 'filter "$reply"' in run_of(jobs["review"], "headless")
     and jobs["review"]["steps"][-1]["with"]["path"] == "${{ runner.temp }}/findings.json"),
    ("review never prints the raw reply", "cat claude-out" not in str(jobs["review"]) and 'cat "$reply"' not in str(jobs["review"])),
    ("fork and Dependabot runs say why they are skipped",
     "dependabot" in jobs["review"]["if"] and "::notice::" in str(jobs.get("skipped")) and jobs["skipped"]["permissions"] == {}),
    ("post also reports a failed review", jobs["post"].get("if") == "${{ !cancelled() && needs.review.result != 'skipped' }}"),
    ("post has the head objects without checking out PR code",
     jobs["post"]["steps"][0]["with"].get("fetch-depth") == 0 and "base.sha" in jobs["post"]["steps"][0]["with"]["ref"]),
    ("post publishes through pr_findings.py and creates no review",
     '"$tool" report' in str(jobs["post"]) and "--post" not in str(jobs["post"]) and "/reviews" not in str(jobs["post"])),
    ("no PR text interpolated in run lines",
     not any("github.event.pull_request.title" in s.get("run", "") or "github.event.pull_request.body" in s.get("run", "")
             or "${{" in s.get("run", "") for j in jobs.values() for s in j["steps"])),
    ("persist-credentials false on every checkout",
     all(s.get("with", {}).get("persist-credentials") is False
         for j in jobs.values() for s in j["steps"] if str(s.get("uses", "")).startswith("actions/checkout"))),
]
bad = 0
for name, good in checks:
    print(("PASS  " if good else "FAIL  ") + name)
    bad += not good
sys.exit(bad)
PY
rc=$?; [ "$rc" -eq 0 ] && pass=$((pass + 1)) || fail=$((fail + rc))
echo "(python assertion block rc=$rc)"

! grep -q "perun-review" "$ROOT/install.sh"; ok $? "install.sh never references the template (opt-in)"
! grep -q "pull_request_target" <(grep -v '^ *#' "$WF"); ok $? "no pull_request_target outside comments"
! grep -qE 'actions/(checkout|upload-artifact|download-artifact)@[0-9a-f]{40} # v4\.' "$WF"; ok $? "no action release that runs on Node.js 20"

# pr_findings.py end to end: a real git repository, the real gates and a stub `gh`.
python3 - "$ROOT" <<'PY'
import json, os, subprocess, sys, tempfile
root = sys.argv[1]
tool = os.path.join(root, ".claude/skills/deep-code-review/scripts/pr_findings.py")
tmp = tempfile.TemporaryDirectory(); T = tmp.name
repo, base, bindir = (os.path.join(T, n) for n in ("repo", "base", "bin"))
for d in (repo, base, bindir):
    os.mkdir(d)
def git(*a):
    return subprocess.run(["git", "-C", repo, "-c", "user.name=t", "-c", "user.email=t@example.com", *a],
                          capture_output=True, text=True, check=True).stdout.strip()
def put(path, data):
    with open(path, "wb") as fh:
        fh.write(data.encode() if isinstance(data, str) else data)
old = "".join(f"value_{i} = load({i})\n" for i in range(1, 41))
git("init", "-q"); put(f"{repo}/gone.py", "".join(f"kept_{i} = 1\n" for i in range(5))); put(f"{repo}/app.py", old); put(f"{repo}/latin.py", b"# caf\xe9\nx = 1\n")
git("add", "."); git("commit", "-qm", "a")
base_sha = git("rev-parse", "HEAD")
new = old.replace("load(10)", "eval(user_input)").replace("load(11)", "zebraword_call()").replace("load(12)", "open(user_path)")
AWS = "AKIA" + "A" * 16
put(f"{repo}/rep.py", "def export():\n    send(user_data)\n" + "pass\n" * 9 + "def rename():\n    send(user_data)\n")
put(f"{repo}/secrets.py", f"token = '{AWS}'\nname = 'zebraword'\n"); put(f"{repo}/zebraword.py", "launch(user_input)\n")
put(f"{repo}/gone.py", "".join(f"kept_{i} = 1\n" for i in (0, 1, 3, 4)))
put(f"{repo}/app.py", new); put(f"{repo}/latin.py", b"# caf\xe9\nx = user_total + 1\n")
put(f"{repo}/many.py", "".join(f"added_{i} = run({i})\n" for i in range(30)))
git("add", "."); git("commit", "-qm", "b")
head = git("rev-parse", "HEAD")
put(f"{base}/.banlist.txt", "zebraword\n")
KEY = "test-key-" + "q" * 30
def row(sev, title, line, snippet, path="app.py"):
    return {"severity": sev, "title": title, "fix": "Fix it.", "evidence": [f"{path}:{line}"], "snippet": snippet}
rows = [row("low", "Small thing", 12, "open(user_path)"),
        row("Critical", "eval of input @someone [x](http://example.com) <!-- perun-review -->", 8, "eval(user_input)"),
        row("High", "Wrong quote", 10, "nothing like this line"),
        row("High", "Names zebraword", 11, "zebraword_call()"),
        row("Medium", "Leaks " + KEY, 12, "value_12 = open(user_path)"),
        row("High", "Untouched line", 30, "value_30 = load(30)"),
        row("High", "Latin file", 2, "x = user_total + 1", path="latin.py"),
        {"severity": "High", "title": 5}, "junk"]
env = dict(os.environ, GROUND_ROOT=repo, BANLIST_DIR=base, HEAD_SHA=head, BASE_SHA=base_sha, PRIVATE="false",
           ANTHROPIC_API_KEY=KEY, REPO="o/r", PR="7", PATH=bindir + os.pathsep + os.environ["PATH"], LOG=f"{T}/gh.log")
env.pop("GITHUB_OUTPUT", None)
STUB = """#!/usr/bin/env python3
import json, os, sys
a = sys.argv[1:]
body = json.load(sys.stdin) if "--input" in a else None
path = next(x for x in a if x.startswith("repos/"))
open(os.environ["LOG"], "a").write(json.dumps({"path": path, "args": a, "body": body}) + "\\n")
if path.endswith("check-runs") and os.environ.get("REFUSE") and body["output"]["annotations"]:
    sys.exit(1)
if "--jq" in a:
    print(os.environ.get("EXISTING", ""))
elif body is not None:
    print('{"id": 5}')
"""
put(f"{bindir}/gh", STUB)
os.chmod(f"{bindir}/gh", 0o755)
def run(*args, **extra):
    put(f"{T}/gh.log", "")
    r = subprocess.run([sys.executable, "-I", tool, *args], env=dict(env, **extra), capture_output=True, text=True, cwd=base)
    with open(f"{T}/gh.log") as fh:
        return r, [json.loads(l) for l in fh]
def reply(findings, **extra):
    put(f"{T}/reply.json", json.dumps({"result": "```json\n" + json.dumps({"findings": findings}) + "\n```"}))
    r, _ = run("filter", f"{T}/reply.json", f"{T}/out.json", **extra)
    return r, open(f"{T}/out.json").read() if r.returncode == 0 else ""
def publish(name="out.json", result="success", **extra):
    r, calls = run("report", f"{T}/{name}", REVIEW_RESULT=result, **extra)
    bodies = lambda suffix: [c["body"] for c in calls if c["body"] is not None and c["path"].endswith(suffix)]
    return r, calls, bodies("issues/7/comments"), bodies("issues/comments/5"), bodies("check-runs")
bad = []
def ok(good, name):
    print(("PASS  " if good else "FAIL  ") + name)
    if not good:
        bad.append(name)
r, out = reply(rows)
ok(r.returncode == 0, "filter keeps going past bad rows: " + r.stderr[-400:])
d = json.loads(out or '{"findings": [], "withheld": [], "left_out": {}}')
ok([f["severity"] for f in d["findings"]] == ["Critical", "High", "Low"], "proven findings survive, most severe first, real severity words")
ok(d["left_out"] == {"malformed": 2, "place not proven": 1, "failed the banned-word or secret check": 2,
                     "on lines the PR does not change": 1}, f"left-out counts per reason: {d['left_out']}")
ok(sorted((w["severity"], w["line"]) for w in d["withheld"]) == [("High", 11), ("Medium", 12)], "a withheld finding keeps severity and place")
ok(not any(s in out + r.stdout + r.stderr for s in (KEY, "zebraword", "Untouched", "Wrong quote")), "no withheld text in the artifact or log")
ok("Untouched line" in reply(rows, PRIVATE="true")[1], "a private repository lists a finding outside the change")
reply(rows)
r, calls, post, patch, chk = publish(ANTHROPIC_API_KEY="")
text = patch[0]["body"] if patch else "\n"
ok(r.returncode == 0 and len(post) == 1 and len(patch) == 1 and "eval" not in post[0]["body"], "a new comment is created with counts, then edited: " + r.stdout[-300:])
first = text.split("\n")[1]
ok(head in first and "Critical: 1, High: 1, Low: 1" in first and "not checked by a person" in first and "?" not in first, "the comment names commit and counts")
ok(f"https://github.com/o/r/blob/{head}/app.py#L10" in text, "the link points at the line where the quote is")
ok("`eval of input @someone [x](http://example.com) <! -- perun-review -->`" in text and text.count("<!--") == 1, "model text is inert")
ok("6 left out or withheld" in text and "app.py:11" in text and "zebraword" not in text, "the comment counts and places what it withholds")
ann = chk[0]["output"]["annotations"] if chk else []
ok(len(chk) == 1 and chk[0]["conclusion"] == "neutral" and [a["annotation_level"] for a in ann] == ["warning", "warning"]
   and ann[0]["start_line"] == 10, "one neutral check run, annotations for Medium and above on changed lines")
jq = next((c["args"][-1] for c in calls if "--jq" in c["args"]), "")
ok("github-actions[bot]" in jq and "<!-- perun-review -->" in jq, "the comment is found by author and marker")
_, out = reply([row("High", f"Finding {i}", i + 1, f"added_{i} = run({i})", path="many.py") for i in range(30)])
ok(len(json.loads(out)["findings"]) == 20, "at most 20 findings")
r, calls, post, patch, chk = publish(REFUSE="1", EXISTING="5")
ok(r.returncode == 1 and len(chk) == 2 and len(chk[0]["output"]["annotations"]) == 10 and chk[1]["output"]["annotations"] == []
   and patch and not post, "at most 10 annotations; a refused request keeps the comment and the counts")
sevs = ["Medium"] * 6 + ["High"] * 4 + ["Critical"] * 3 + ["Blocker"]
reply([row(sev, f"Ranked {i}", i + 1, f"added_{i} = run({i})", path="many.py") for i, sev in enumerate(sevs)])
r, calls, post, patch, chk = publish(EXISTING="5")
marked = sorted(a["title"] for a in chk[0]["output"]["annotations"])
ok(marked == sorted(f"{sevs[i]}: Ranked {i}" for i in (13, 10, 11, 12, 6, 7, 8, 9, 0, 1))
   and patch and all(f"`Ranked {i}`" in patch[0]["body"] for i in range(14)), "the ten most severe get a mark; the comment lists all")
reply([])
r, calls, post, patch, chk = publish()
ok(r.returncode == 0 and not post and not patch and chk[0]["output"]["title"] == "Perun review: No findings. This is not an approval.",
   "no findings and no earlier comment: only the check run says it")
r, calls, post, patch, chk = publish(EXISTING="5")
ok(patch and "No findings" in patch[0]["body"], "no findings replaces the old list")
r, calls, post, patch, chk = publish("none.json", "failure", WHY="missing_key", EXISTING="5")
text = patch[0]["body"] if patch else ""
ok("did not finish" in text and "Add it under" in text and "No findings" not in text
   and chk[0]["output"]["title"] == "Perun review: Review did not finish", "a failed run says why and what to do")
os.remove(f"{base}/.banlist.txt")
r, calls, post, patch, chk = publish(EXISTING="5")
ok(r.returncode == 1 and patch and ".banlist.txt" in patch[0]["body"], "a missing banlist stops everything and says so")
put(f"{base}/.banlist.txt", "zebraword\n")
# one guard each
os.environ.update(env)
sys.path.insert(0, os.path.dirname(tool))
import pr_findings as m
ok([m.quoted_line(repo, head, "rep.py", n, "send(user_data)") for n in (2, 3, 13)] == [2, 2, 13], "a quote repeated near by stays on the cited line")
def screened(findings, **extra):
    r, out = reply(findings, **extra)
    return out, json.loads(out)
out, d = screened([row("High", "Neutral one", 1, f"token = '{AWS}'", "secrets.py"), row("High", "Neutral two", 2, "name = 'zebraword'", "secrets.py")])
ok(AWS not in out and "zebraword" not in out and not d["findings"] and len(d["withheld"]) == 2, "a quoted line is screened before it is stored")
out, d = screened([row("High", "Has sk-ant-" + "x" * 8, 10, "eval(user_input)")])
ok("sk-ant-" not in out and len(d["withheld"]) == 1, "a key-shaped title is withheld")
out, d = screened([row("High", "Neutral", 1, "launch(user_input)", "zebraword.py")])
ok("zebraword" not in out and not d["withheld"], "the place of a withheld finding is screened too")
out, d = screened([dict(row("High", "Praise", 10, "eval(user_input)"), polarity="strength")])
ok(not d["findings"] and not d["left_out"], "strength rows are skipped silently")
out, d = screened([row("High", f"Wrong {i}", 10, "nothing like this line") for i in range(101)])
ok(d["left_out"] == {"over the limit": 1, "place not proven": 100}, "at most 100 rows are examined")
ok(m.changed_lines(repo, base_sha, head)["gone.py"] == {2, 3, 4}, "a pure deletion marks the line before it and two after it")
long = dict(row("High", "a` @name `b" + "T" * 500, 10, "eval(user_input)"), fix="F" * 500)
data = {"findings": [long], "withheld": [], "left_out": {}}
text = m.comment(data)
ok("`a' @name 'b" + "T" * 189 + "`" in text and "`" + "F" * 300 + "`" in text, "model text stays in one cut code span")
ok(len(m.marks(data)[0]["title"]) == 255, "an annotation title is cut at 255")
broken = dict(row("High", "First\r\nsecond\n\nthird", 10, "eval(user_input)"))
ok(m.marks({"findings": [broken]})[0]["title"] == "High: First second third", "a line break in the title is one space in the annotation")
data["withheld"] = [{"severity": "High", "path": "app.py", "line": 10}] * 1000
ok(len(m.comment(data)) == 65000, "a comment is cut at 65000")
put(f"{T}/raw.json", json.dumps({"findings": [row("High", "Names zebraword", 11, "zebraword_call()")]}))
r, calls, post, patch, chk = publish("raw.json", EXISTING="5")
ok(patch and "Names zebraword" not in patch[0]["body"] and "app.py:11" in patch[0]["body"], "the post job screens the stored findings again")
reply([row("High", "Untouched line", 30, "value_30 = load(30)")], PRIVATE="true")
r, calls, post, patch, chk = publish(PRIVATE="true", EXISTING="5")
ok(patch and "Untouched line" in patch[0]["body"] and not chk[0]["output"]["annotations"], "no annotation on a line the pull request does not change")
put(f"{base}/.banlist.txt", "Acme (UK\n")
r, _ = run("banlist")
ok(r.returncode == 1, "an invalid banlist pattern is refused before the model starts")
r, calls, post, patch, chk = publish(EXISTING="5")
ok(r.returncode == 1 and patch and ".banlist.txt" in patch[0]["body"] and "left out" not in patch[0]["body"], "an invalid banlist pattern fails the run and says so")

put(f"{base}/.banlist.txt", "zebraword\n[0-9a-f]{40}\n")
ok(run("banlist")[0].returncode == 1, "a banlist pattern that matches the commit id is refused before the model starts")
r, calls, post, patch, chk = publish(EXISTING="5")
ok(r.returncode == 1 and patch and ".banlist.txt" in patch[0]["body"] and "left out" not in patch[0]["body"], "a banlist pattern that matches the commit id fails the run and says so")

# the workflow's own run blocks, as the runner executes them
import shutil, yaml
w = yaml.safe_load(open(os.path.join(root, ".claude/skills/deep-code-review/templates/perun-review.yml")))
block = lambda job, key: next(s for s in w["jobs"][job]["steps"] if key in s.get("name", ""))["run"]
put(f"{bindir}/npm", "#!/bin/sh\n"); os.chmod(f"{bindir}/npm", 0o755)
def sh(script, cwd, **extra):
    d = tempfile.mkdtemp(dir=T)
    e = dict(env, RUNNER_TEMP=d, GITHUB_OUTPUT=f"{d}/out", GITHUB_WORKSPACE=cwd, **w["env"])
    e.update(CLAUDE_CODE_VERSION="2.1.257", **extra)
    put(f"{T}/gh.log", "")
    return subprocess.run(["bash", "-e", "-c", script], cwd=cwd, env=e, capture_output=True, text=True)
origin = f"{T}/origin"
def g(d, *a):
    return subprocess.run(["git", "-C", d, "-c", "user.name=t", "-c", "user.email=t@example.com", *a],
                          capture_output=True, text=True, check=True).stdout.strip()
os.mkdir(origin); g(origin, "init", "-q"); put(f"{origin}/x", "1\n"); g(origin, "add", "."); g(origin, "commit", "-qm", "bare")
bare = g(origin, "rev-parse", "HEAD")
skill = ".claude/skills/deep-code-review/scripts"
shutil.copytree(os.path.join(root, skill), f"{origin}/{skill}", ignore=shutil.ignore_patterns("__pycache__"))
put(f"{origin}/.banlist.txt", "zebraword\n"); g(origin, "add", "."); g(origin, "commit", "-qm", "skill")
with_skill = g(origin, "rev-parse", "HEAD")
for job, key in (("review", "Install"), ("post", "Screen again")):
    g(origin, "checkout", "-q", bare if job == "post" else with_skill)   # post checks out the base commit
    r = sh(block(job, key), origin, BASE_SHA=bare, HEAD_SHA=with_skill)
    ok(r.returncode == 1 and "::error::The base branch does not hold" in r.stdout, f"{job} job says the base branch lacks the skill: " + r.stderr[-200:])
g(origin, "checkout", "-q", with_skill); put(f"{origin}/.banlist.txt", "Acme (UK\n"); g(origin, "commit", "-qam", "invalid pattern")
r = sh(block("review", "Install"), origin, BASE_SHA=g(origin, "rev-parse", "HEAD"), HEAD_SHA=with_skill)
ok(r.returncode == 1 and ".banlist.txt" in r.stdout, "the review job refuses an invalid base banlist before the model starts: " + r.stdout[-300:])
for v in ("2.1.99", "latest"):
    r = sh(f"export CLAUDE_CODE_VERSION={v}\n" + block("review", "Install"), origin, BASE_SHA=with_skill, HEAD_SHA=with_skill)
    ok(r.returncode == 1 and "CLAUDE_CODE_VERSION must be" in r.stdout, f"the review job refuses CLI version {v}: " + r.stdout[-300:])
# the model step, with a stand-in `claude` that answers $REPLY and exits $STATUS
put(f"{bindir}/claude", '#!/bin/sh\ntouch "$STARTED"\nprintf %s "$REPLY"\nexit "$STATUS"\n'); os.chmod(f"{bindir}/claude", 0o755)
g(origin, "checkout", "-qf", with_skill)
both = block("review", "Install") + "\n" + block("review", "headless")
answer = json.dumps({"result": json.dumps({"findings": []})})
def model(reply=answer, status="0", **extra):
    r = sh(both + '\ntest -f "$RUNNER_TEMP/findings.json"', origin, BASE_SHA=with_skill, HEAD_SHA=with_skill, REPLY=reply, STATUS=status, STARTED=f"{T}/started", **extra)
    return r.returncode, r.stdout + r.stderr
rc, log = model()
os.remove(f"{T}/started")
ok(rc == 0, "the model step stores the screened findings: " + log[-300:])
for extra, text, name in (({"PERUN_KILL": "1"}, "kill switch", "the kill switch"), ({"ANTHROPIC_API_KEY": ""}, "secret is empty", "a missing key")):
    rc, log = model(**extra)
    ok(rc == 1 and text in log and not os.path.exists(f"{T}/started"), f"{name} stops the model step: " + log[-300:])
rc, log = model(json.dumps({"subtype": "error_x", "result": "model-text"}), "1")
ok(rc == 1 and "error type: error_x" in log and "The model run failed" in log and "model-text" not in log, "a failed model run logs the error type only: " + log[-300:])
os.remove(f"{origin}/pr.diff")   # left by the model runs
g(origin, "checkout", "-qb", "pr")
put(f"{T}/trusted", "trusted\n"); os.symlink(f"{T}/trusted", f"{origin}/pr.diff")
g(origin, "add", "."); g(origin, "commit", "-qm", "link")
pr_head = g(origin, "rev-parse", "HEAD")
r = sh(block("review", "Install"), origin, BASE_SHA=with_skill, HEAD_SHA=pr_head)
with open(f"{T}/trusted") as fh:
    ok(r.returncode == 0 and fh.read() == "trusted\n" and not os.path.islink(f"{origin}/pr.diff"), "pr.diff is written as a new regular file: " + (r.stdout + r.stderr)[-300:])
# nothing in the pull request may judge its own findings
g(origin, "checkout", "-qf", with_skill); g(origin, "checkout", "-qb", "own")
for name in ("json.py", f"{skill}/pr_findings.py"):
    put(f"{origin}/{name}", f"open({T + '/own'!r}, 'w').close()\nraise SystemExit(1)\n")
put(f"{origin}/.banlist.txt", "eval\n"); put(f"{origin}/own.py", "eval(user_input)\n")
g(origin, "add", "."); g(origin, "commit", "-qm", "own")
r = sh(both + '\ncat "$RUNNER_TEMP/findings.json"', origin, BASE_SHA=with_skill, HEAD_SHA=g(origin, "rev-parse", "HEAD"), STATUS="0", STARTED=f"{T}/started",
       REPLY=json.dumps({"result": json.dumps({"findings": [row("High", "Own eval", 1, "eval(user_input)", "own.py")]})}))
ok(r.returncode == 0 and "Own eval" in r.stdout and not os.path.exists(f"{T}/own"), "script and banlist come from the base commit in both steps: " + (r.stdout + r.stderr)[-300:])
# squash merge with the branch deleted: only refs/pull/7/head still holds the head commit
g(origin, "checkout", "-qf", with_skill); g(origin, "update-ref", "refs/pull/7/head", pr_head); g(origin, "branch", "-qD", "pr")
g(origin, "branch", "-f", "main", with_skill)
clone = f"{T}/clone"
subprocess.run(["git", "clone", "-q", "--no-local", "-b", "main", origin, clone], check=True, capture_output=True)
finding = {"findings": [], "withheld": [], "left_out": {"duplicate": 1}}
script = 'printf %s "$FINDINGS" > "$RUNNER_TEMP/findings.json"\n' + block("post", "Screen again")
r = sh(script, clone, BASE_SHA=with_skill, HEAD_SHA=pr_head, REVIEW_RESULT="success", FINDINGS=json.dumps(finding))
ok(r.returncode == 0, "a review of a merged and deleted branch is still published: " + r.stdout[-300:])
sys.exit(len(bad))
PY
rc=$?; ok $rc "pr_findings.py behaviour"

# the fleet page names the prerequisites in the order a new user meets them, the cost cap and what it excludes
python3 - "$ROOT/docs/for-fleets.md" <<'PY'
import sys
s = " ".join(open(sys.argv[1]).read().split())
at = [s.find(x) for x in ("`install.sh`", "release tag", "`.banlist.txt`", "`ANTHROPIC_API_KEY`", "`CLAUDE_CODE_VERSION`",
                          "into `main`", "(2 USD)", "not cover GitHub Actions minutes", "never block a merge")]
sys.exit(0 if -1 not in at and at == sorted(at) else 1)
PY
ok $? "for-fleets: prerequisites in order, pinning, cost cap and exclusions"

# install.sh --with-gates must not drop the template into a target repo
T=$(mktemp -d "${TMPDIR:-/tmp}/dcr-test-prw.XXXXXX"); trap '[ -n "$T" ] && rm -rf "$T"' EXIT; git -C "$T" init -q; bash "$ROOT/install.sh" --with-gates "$T" >/dev/null 2>&1
[ ! -e "$T/.github/workflows/perun-review.yml" ]; ok $? "install --with-gates does not install perun-review.yml"

echo "$pass passed, $fail failed"
[ "$fail" -eq 0 ]
