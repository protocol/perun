#!/usr/bin/env python3
"""pr_findings.py filter|report|why — screen and publish the findings of templates/perun-review.yml.

Purpose: one finding with a problem costs only itself. Each row is rebuilt with fixed field types, proven
against the PR head (finding_ground_check.py) and passed alone through a post_review.sh dry run (banned
words, secrets). A proven row that fails that gate is shown as severity and place only; every other
dropped row is only counted.

  filter CLAUDE_OUT OUT   review job: screen the model reply and write the only file that leaves the job
  report FINDINGS         post job: screen again, then write one PR comment and one new check run (gh)
  banlist                 exit 1 when .banlist.txt cannot screen (missing, empty, invalid, or matching the commit id or standard text)
  why CODE                print the ::error:: line for a failure code

Environment: GROUND_ROOT (git checkout holding both commits), BANLIST_DIR (trusted directory with
.banlist.txt), HEAD_SHA, BASE_SHA, PRIVATE ("true" lists findings on lines the PR does not change; a
public repository only counts them), ANTHROPIC_API_KEY (filter: the exact value is refused), and for
report: REPO, PR, GH_TOKEN, REVIEW_RESULT, WHY.
Exit 0 on success; 1 on a setup error or a refused GitHub request; findings alone never fail a run.
Side effects: filter writes OUT; report writes to GitHub. Model text is never printed to the log.
"""
import collections, json, os, re, subprocess, sys, tempfile
from urllib.parse import quote

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from finding_ground_check import check, parse  # noqa: E402
from merge_findings import merge  # noqa: E402

MARKER = "<!-- perun-review -->"
SEVERITIES = {s.lower(): s for s in ("Blocker", "Critical", "High", "Medium", "Low", "Nit")}
ORDER = list(SEVERITIES.values()) + ["Unrated"]
LEVEL = {"Blocker": "warning", "Critical": "warning", "High": "warning", "Medium": "notice"}  # never "failure"
MAX_ROWS, MAX_SHOWN, MAX_MARKS = 100, 20, 10
UNPROVEN, OUTSIDE, REFUSED = "place not proven", "on lines the PR does not change", "failed the banned-word or secret check"
WHY = {
    "missing_key": "The ANTHROPIC_API_KEY secret is empty or missing. Add it under Settings > Secrets and variables > Actions.",
    "version": "CLAUDE_CODE_VERSION must be an exact version, 2.1.257 or later. Set it in perun-review.yml "
               "(npm view @anthropic-ai/claude-code version).",
    "banlist": ".banlist.txt on the base branch is missing or empty, or a pattern in it is invalid or matches the "
               "review's own standard text or the commit id. Fix it and merge.",
    "stopped": "The kill switch PERUN_KILL is 1. Unset the repository variable to run reviews again.",
    "install": "Installing the Claude Code CLI failed. Check CLAUDE_CODE_VERSION and the review job log.",
    "model": "The model run failed (rejected key, no credit, spend cap reached or API error). "
             "See the error type in the review job log, then re-run.",
    "output": "The model reply was not the expected JSON. Re-run the job.",
}
UNKNOWN = "See the job log, then re-run."


def changed_lines(root, base, head):
    """{path: line numbers the PR changes on the head side}. A pure deletion marks the line before it and two after it."""
    out = subprocess.run(["git", "-C", root, "-c", "core.quotePath=false", "diff", "-U0", "--no-color", "--no-ext-diff",
                          "--src-prefix=a/", "--dst-prefix=b/", f"{base}...{head}"],
                         capture_output=True, check=True, encoding="utf-8", errors="replace").stdout
    lines, path, header = collections.defaultdict(set), None, False
    for row in out.split("\n"):
        if row.startswith("diff --git "):
            path, header = None, True
        elif header and row.startswith("+++ b/"):
            path = row[6:].rstrip("\t")
        elif row.startswith("@@"):
            header = False
            m = re.match(r"@@ -\S+ \+(\d+)(?:,(\d+))? @@", row)
            if m and path:
                start, count = int(m[1]), int(m[2] if m[2] is not None else 1)
                lines[path].update(range(start, start + count) if count else range(start, start + 3))
    return lines


def quoted_line(root, head, path, cited, snippet):
    """The line where the quoted snippet starts, nearest to the cited line (the proof check allows a few lines off)."""
    text = subprocess.run(["git", "-C", root, "show", f"{head}:./{path}"], capture_output=True,
                          encoding="utf-8", errors="replace").stdout.splitlines()
    norm = lambda rows: re.sub(r"\s+", " ", " ".join(rows)).strip()
    want = norm([snippet])
    for i in sorted(range(len(text)), key=lambda i: abs(i + 1 - cited)):
        if 0 <= norm(text[i:i + 20]).find(want) < len(norm(text[i:i + 1])):  # the quote starts on this line
            return i + 1
    return cited


def rebuild(raw, n):
    """A row with fixed field types, or None. The model's id is replaced."""
    if not isinstance(raw, dict):
        return None
    ev, title = raw.get("evidence"), raw.get("title")
    if not (isinstance(ev, list) and ev and isinstance(ev[0], str) and len(ev[0]) <= 300 and isinstance(title, str)
            and title.strip()):
        return None
    row = {k: raw[k] if isinstance(raw.get(k), str) else "" for k in ("fix", "snippet")}
    row.update(id=f"F{n}", title=title, evidence=[ev[0]],
               severity=SEVERITIES.get(str(raw.get("severity", "")).strip().lower(), "Unrated"))
    return row


def dry_run(rows, head):
    """True when post_review.sh accepts these rows without --post. With no rows, only the banlist and the commit id are tested."""
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "rows.json")
        with open(path, "w", encoding="utf-8") as fh:
            json.dump({"start_sha": head, "findings": rows}, fh)
        r = subprocess.run(["bash", os.path.join(HERE, "post_review.sh"), "0", path], capture_output=True,
                           cwd=HERE)
    return r.returncode == 0


def gate(row, head, probe=False):
    """True when post_review.sh, as a dry run on this row alone, accepts it and it holds no model key.
    The quoted line is stored, so it is screened as the observation. A probe quotes the file itself, is never
    stored or shown, and so its quote is not screened."""
    key = os.environ.get("ANTHROPIC_API_KEY", "").strip()
    text = json.dumps({**row, "snippet": ""} if probe else row, ensure_ascii=False)
    if "sk-ant-" in text or (key and key in text):
        return False
    return dry_run([row if probe else {**row, "observation": row["snippet"]}], head)


def screen(data):
    """Screen {"findings", "withheld", "left_out"}; return the same shape. Running it twice changes nothing."""
    root, head = os.environ["GROUND_ROOT"], os.environ["HEAD_SHA"]
    changed = changed_lines(root, os.environ["BASE_SHA"], head)
    private = os.environ.get("PRIVATE") == "true"
    left = collections.Counter(data.get("left_out") or {})
    good, withheld = [], []
    rows = [rebuild(r, n) for n, r in enumerate(data["findings"], 1)
            if not (isinstance(r, dict) and r.get("polarity") == "strength")]
    left["malformed"] += rows.count(None)
    rows = sorted((r for r in rows if r), key=lambda r: ORDER.index(r["severity"]))
    left["over the limit"] += max(0, len(rows) - MAX_ROWS)

    def place(sev, path, line):
        """Keep a withheld finding usable: severity and place, if those two pass the gate themselves."""
        probe = {"id": "F0", "severity": sev, "title": "Withheld finding", "evidence": [f"{path}:{line}"],
                 "snippet": "", "fix": ""}
        src = subprocess.run(["git", "-C", root, "show", f"{head}:./{path}"], capture_output=True,
                             encoding="utf-8", errors="replace").stdout.splitlines()
        probe["snippet"] = next((s for s in src[line - 1:line + 4] if len(s.strip()) >= 8), "")
        # The probe quotes the file, not the model. An empty or refused probe leaves the finding counted only.
        return probe["snippet"] != "" and gate(probe, head, probe=True)

    for row in rows[:MAX_ROWS]:
        try:
            ok, _ = check(row, root, head)
            if ok:
                path, cited, _ = parse(row["evidence"][0])
                line = quoted_line(root, head, path, cited, row["snippet"])
        except Exception:  # any error costs this row only
            ok = False
        if not ok:
            left[UNPROVEN] += 1
        elif not private and line not in changed.get(path, ()):
            left[OUTSIDE] += 1
        elif gate(row, head):
            good.append(row)
        else:
            left[REFUSED] += 1
            if place(row["severity"], path, line):
                withheld.append({"severity": row["severity"], "path": path, "line": line})
    merged = merge(good, MAX_SHOWN, root, head, floor=False)
    left["duplicate"] += merged["dropped"]["duplicate"]
    left["over the limit"] += merged["dropped"]["over_cap"]
    for old in data.get("withheld") or []:  # already counted by the first screen
        sev, path, line = old.get("severity"), old.get("path"), old.get("line")
        if sev in ORDER and isinstance(path, str) and isinstance(line, int) and line > 0 and not os.path.isabs(path) \
                and ".." not in path.split("/") and place(sev, path, line):
            withheld.append({"severity": sev, "path": path, "line": line})
        else:
            left[REFUSED] += 1
    return {"findings": merged["findings"], "withheld": withheld[:MAX_SHOWN], "left_out": {k: v for k, v in left.items() if v}}


def inert(text, limit):
    """Model text as one inline code span: mentions, links, images and HTML in it do nothing."""
    text = " ".join(text.split()).replace("`", "'").replace("<!--", "<! --")
    return "`" + (text[:limit] or "-") + "`"


def counts(data):
    c = collections.Counter(f["severity"] for f in data["findings"])
    left = sum(data["left_out"].values())
    head = ", ".join(f"{s}: {c[s]}" for s in ORDER if c[s])
    if not left:
        return head or "No findings. This is not an approval."
    return (head or "0 findings shown") + f", {left} left out or withheld"


def comment(data):
    repo, head = os.environ["REPO"], os.environ["HEAD_SHA"]

    def link(path, line):
        return f"[{inert(f'{path}:{line}', 300)}](https://github.com/{repo}/blob/{head}/{quote(path)}#L{line})"

    out = [MARKER, f"**Perun review of `{head}`**: {counts(data)}. Automated, not checked by a person."]
    if data["left_out"]:
        out += ["", "Left out or withheld: " + ", ".join(f"{v} {k}" for k, v in sorted(data["left_out"].items())) + "."]
    out.append("")
    for n, f in enumerate(data["findings"], 1):
        path, cited, _ = parse(f["evidence"][0])
        line = quoted_line(os.environ["GROUND_ROOT"], head, path, cited, f["snippet"])
        out += [f"{n}. **{f['severity']}** {inert(f['title'], 200)} at {link(path, line)}",
                f"   Fix: {inert(f['fix'], 300)}"]
    if data["withheld"]:
        out += ["", f"Text withheld because it {REFUSED}:"]
        out += [f"- **{w['severity']}** at {link(w['path'], w['line'])}" for w in data["withheld"]]
    return "\n".join(out)[:65000]


def marks(data):
    """At most MAX_MARKS annotations, most severe first, on changed lines only."""
    root, head = os.environ["GROUND_ROOT"], os.environ["HEAD_SHA"]
    changed, out = changed_lines(root, os.environ["BASE_SHA"], head), []
    for f in data["findings"]:
        path, cited, _ = parse(f["evidence"][0])
        line = quoted_line(root, head, path, cited, f["snippet"])
        if f["severity"] in LEVEL and line in changed.get(path, ()):
            out.append({"path": path, "start_line": line, "end_line": line, "annotation_level": LEVEL[f["severity"]],
                        "title": f"{f['severity']}: {' '.join(f['title'].split())}"[:255], "message": (f["fix"] or f["title"])[:600]})
    return out[:MAX_MARKS]


def gh(*args, body=None):
    r = subprocess.run(["gh", "api", *args] + (["--input", "-"] if body is not None else []),
                       input=None if body is None else json.dumps(body), capture_output=True, text=True)
    if r.returncode:
        print(f"::error::GitHub refused a request. The post job needs `pull-requests: write` and `checks: write`; "
              f"check the workflow and the organization's Actions settings, then re-run. {r.stderr.strip()[:300]}")
        raise RuntimeError("gh")
    return r.stdout


def upsert(body, placeholder, create):
    """Edit the bot's own marked comment. A new one is created short and filled by an edit, so the first
    notification carries no finding text. With create False and no comment, write nothing."""
    repo, pr = os.environ["REPO"], os.environ["PR"]
    found = gh(f"repos/{repo}/issues/{pr}/comments", "--paginate", "--jq",
               f'.[] | select(.user.login=="github-actions[bot]" and (.body|startswith("{MARKER}"))) | .id').split()
    if found:
        cid = found[0]
    elif create:
        cid = json.loads(gh(f"repos/{repo}/issues/{pr}/comments", body={"body": placeholder}))["id"]
    else:
        return
    gh("-X", "PATCH", f"repos/{repo}/issues/comments/{cid}", body={"body": body})


def check_run(title, summary, annotations):
    """A new neutral check run each time: an update would add annotations to the old ones."""
    body = {"name": "perun-review", "head_sha": os.environ["HEAD_SHA"], "status": "completed", "conclusion": "neutral",
            "output": {"title": title, "summary": summary, "annotations": annotations}}
    try:
        gh(f"repos/{os.environ['REPO']}/check-runs", body=body)
    except RuntimeError:
        if annotations:  # keep the counts even when the annotations are refused
            body["output"]["annotations"] = []
            gh(f"repos/{os.environ['REPO']}/check-runs", body=body)
        raise


def report(path):
    head, why, data = os.environ["HEAD_SHA"], os.environ.get("WHY", ""), None
    bad = 0
    if os.environ.get("REVIEW_RESULT") == "success":
        if not dry_run([], head):
            why, bad = "banlist", 1
        else:
            try:
                with open(path, encoding="utf-8") as fh:
                    data = screen(json.load(fh))
            except Exception as e:
                print(f"::error::cannot screen the findings: {type(e).__name__}")
                bad = 1
    if data is None:
        reason = WHY.get(why, UNKNOWN)
        print(f"::error::Perun review did not finish. {reason}")
        title, annotations, create = "Review did not finish", [], True
        body = f"{MARKER}\n**Perun review of `{head}` did not finish.** {reason}"
        placeholder, summary = body, reason
    else:
        title, annotations = counts(data), marks(data)
        create = bool(data["findings"] or data["left_out"])
        body = comment(data)
        summary = f"{title}. Automated, not checked by a person."
        placeholder = f"{MARKER}\n**Perun review of `{head}`**: {title}. The list follows in an edit of this comment."
    for send in (lambda: upsert(body, placeholder, create),
                 lambda: check_run(f"Perun review: {title}"[:255], summary, annotations)):
        try:
            send()
        except Exception as e:
            print(f"::error::publishing failed: {type(e).__name__}")
            bad = 1
    return bad


def filter_reply(reply, out):
    try:
        with open(reply, encoding="utf-8") as fh:
            text = json.load(fh)["result"].strip()
        rows = json.loads(re.sub(r"^```(?:json)?\s*|\s*```$", "", text))["findings"]
        assert isinstance(rows, list)
    except Exception as e:
        print(f"::error::{WHY['output']} ({type(e).__name__})")
        with open(os.environ.get("GITHUB_OUTPUT", os.devnull), "a") as fh:
            fh.write("why=output\n")
        return 1
    data = screen({"findings": rows})
    with open(out, "w", encoding="utf-8") as fh:
        json.dump(data, fh)
    print(f"perun: {counts(data)}")
    return 0


def main(argv):
    if len(argv) == 3 and argv[1] == "why":
        print(f"::error::{WHY.get(argv[2], UNKNOWN)}")
        return 0
    if len(argv) == 2 and argv[1] == "banlist":
        return 0 if dry_run([], os.environ["HEAD_SHA"]) else 1
    if len(argv) == 4 and argv[1] == "filter":
        return filter_reply(argv[2], argv[3])
    if len(argv) == 3 and argv[1] == "report":
        return report(argv[2])
    print("usage: pr_findings.py filter CLAUDE_OUT OUT | report FINDINGS | why CODE | banlist", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
