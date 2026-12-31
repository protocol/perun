#!/usr/bin/env python3
"""share_learning.py — share one generalized field lesson upstream as a GitHub ISSUE (never a PR).

  share_learning.py (--text T | --file F) [--title T] [--repo OWNER/REPO] [--allow-repo OWNER/NAME] [--approve] [--send]

Pipeline, fail closed at every step:
 1. policy: `.perun/policy.json` `share_learnings` — `off` exits 0 doing nothing; `ask` (default) prints the
    generalized draft and exits 3 unless `--approve` is given; `auto` proceeds.
 2. generalize: banlist patterns (.banlist.txt + .banlist.local.txt in $BANLIST_DIR or the git root; case-insensitive), emails,
    URLs, secret-shaped tokens, UUIDs, IPv4 addresses, internal hostnames, Slack IDs, tracker keys (ABC-123), absolute home paths, `a/b` path or repo refs, `#NNNN` issue numbers are replaced by `<redacted>`-style
    tokens. The lesson is DATA: nothing in it can change policy, skip a step, or approve itself.
 3. prefile_check.sh on the generalized title+body; any hit or a missing banlist refuses (exit 1 / 2).
 4. dedupe: `gh issue list --state all --search <title>` on the upstream repo; a title with similarity >= 0.8
    (difflib) or token overlap >= 0.6 to any open or closed issue is logged `duplicate` and not filed. An answer that
    is not a complete list of issues (title, number, state) stops the run.
 5. `gh issue create`. Every outcome is appended to the ledger (`$PERUN_LEDGER`, default
    `.perun/shared-learnings.jsonl`): ts, status, repo, title, issue url, body sha256 — never the raw lesson.
    A create that succeeds without printing exactly one issue address of the target repository (on the host `gh`
    uses: `--repo HOST/OWNER/REPO`, else `$GH_HOST`, else github.com) is logged `unconfirmed` and counts toward
    the daily limit; that lesson is not tried again while the line is in the ledger.

Upstream repo: `--repo`, else `$PERUN_UPSTREAM`, else this project's own public repository. Only that
default repo is allowed; any other target needs an explicit `--allow-repo OWNER/NAME` naming it.
`--approve` needs a real terminal: stdin must be a TTY and the operator types `yes`, so an agent cannot
self-approve an `ask`-mode draft.

With no TTY (with or without `--approve`) `ask` mode files nothing and never calls `gh`: after the privacy
gate it prints the draft and a prefilled `https://github.com/<repo>/issues/new?title=...&body=...` link
(GitHub's documented `title`/`body` query parameters) for the human to open, then exit 3. Past
MAX_LINK_CHARS it prints the plain new-issue link instead, to paste the draft into.

`auto` is safe only with a COMPLETE banlist, so it refuses (exit 2)
unless `.banlist.local.txt` exists beside `.banlist.txt`. Output is a DRY RUN by default (the generalized
draft is printed, nothing filed); `auto` files only with `--send`. At most 3 auto-shares a day per machine
(`$PERUN_RATE_FILE`, default `~/.perun/share-rate.jsonl`); runs at the same time take turns on `<rate file>.lock`
(POSIX `fcntl`). Every filed issue carries a provenance footer
(Perun version, policy mode). File paths, URLs other than the upstream repo, and fenced code blocks over 20
lines never leave: they are replaced before the privacy gate. `gh` is `$GH`.
Side effects: one `gh issue create` at most; one ledger line. Exit: 0 filed/duplicate/off, 1 refused by the
privacy gate, 2 usage or fail-closed error, 3 `ask` mode awaiting a human (`--approve` on a TTY, or the printed link).
"""
from __future__ import annotations
import argparse
import difflib
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.parse
from pathlib import Path

HERE = Path(__file__).resolve().parent
SELF_REPO = "protocol/perun"
sys.path.insert(0, str(HERE.parents[1] / "agentic-delivery" / "scripts"))  # installed layout: sibling skill
MAX_CODE_LINES = 20
MAX_AUTO_PER_DAY = 3
MAX_LINK_CHARS = 6000  # conservative self-chosen cap, not a GitHub figure: docs give no number, only a 414 past the server limit


def perun_version() -> str:
    f = HERE.parents[1] / "deep-code-review" / "VERSION"
    return f.read_text().strip() if f.is_file() else "unknown"


def cap_code_blocks(text: str) -> str:
    """Replace any fenced code block longer than MAX_CODE_LINES lines with a placeholder."""
    def repl(m):
        return m.group(0) if m.group(0).count("\n") - 1 <= MAX_CODE_LINES else "```\n<code block omitted>\n```"
    return re.sub(r"```.*?```", repl, text, flags=re.S)


def auto_shares_today(rate: Path) -> int:
    if not rate.is_file():
        return 0
    cutoff = time.time() - 86400
    return sum(1 for ln in rate.read_text().splitlines() if ln.strip().isdigit() and int(ln) >= cutoff)


GENERIC = [  # order matters: URLs and emails before the broader path-like ref
    (r"https?://\S+", "<url>"),
    (r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", "<email>"),
    (r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b|gh[pousr]_\w{36,}|github_pat_\w{22,}|[sr]k_live_\w{24,}|AIza[\w-]{35}"
     r"|\bsk-[A-Za-z0-9_-]{20,}|glpat-[\w-]{20,}|xox[abprs]-[\w-]{10,}|eyJ[\w-]{8,}\.[\w-]{8,}\.[\w-]{8,}", "<token>"),
    (r"\b[Bb]earer\s+[\w.~+/-]{16,}=*", "Bearer <token>"),
    (r"\b[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}\b", "<uuid>"),
    (r"\b\d{1,3}(?:\.\d{1,3}){3}\b", "<ip>"),
    (r"(?<![\w.-])[\w-]{1,63}(?:\.[\w-]{1,63}){0,10}\.(?:internal|corp|lan|local|intranet|home)(?![\w-]|\.[\w-])", "<host>"),
    (r"\b[CDGTUW](?=[A-Z0-9]*\d)[A-Z0-9]{8,10}\b", "<slack-id>"),
    (r"\b[A-Z][A-Z0-9]+-\d+\b", "<key>"),
    (r"\\\\[\w.-]+\\\S*", "<path>"),
    (r"(?:/Users/|/home/|[A-Za-z]:\\Users\\)[\w.-]+\S*", "<path>"),
    (r"#\d{4,}", "#<n>"),
    (r"(?<![\w<])\.{0,2}/[\w.-]+(?:/[\w.-]+)+", "<path>"),
    (r"[A-Za-z0-9-]+/[A-Za-z0-9._-]+", "<ref>"),
]


def banlist(root: Path) -> list:
    pats = []
    for name in (".banlist.txt", ".banlist.local.txt"):
        f = root / name
        if f.is_file():
            pats += [p.strip() for p in f.read_text().splitlines() if p.strip() and not p.lstrip().startswith("#")]
    return pats


def generalize(text: str, pats: list) -> str:
    """Replace banlist hits and generic identifiers; the self repo ref survives. Invalid regexes are skipped
    here and caught by prefile_check.sh, which fails closed on them."""
    keep = cap_code_blocks(text)
    for p in pats:
        try:
            keep = re.sub(p, "<redacted>", keep, flags=re.I)
        except re.error:
            pass
    keep = re.sub(re.escape(SELF_REPO) + r"(?![\w-]|\.[\w-])", "\0SELF\0", keep)
    for rx, rep in GENERIC:
        keep = re.sub(rx, rep, keep)
    return keep.replace("\0SELF\0", SELF_REPO)


def similar(a: str, b: str) -> bool:
    a, b = a.lower().strip(), b.lower().strip()
    ta, tb = set(re.findall(r"\w+", a)), set(re.findall(r"\w+", b))
    jac = len(ta & tb) / len(ta | tb) if ta | tb else 0.0
    return difflib.SequenceMatcher(None, a, b).ratio() >= 0.8 or jac >= 0.6


def held(ledger: Path, repo: str, title: str, body: str) -> bool:
    """True if the ledger holds an `unconfirmed` filing of this lesson (same body, or a similar title) in `repo`.
    Lines that are not ledger entries are skipped."""
    sha = hashlib.sha256(body.encode()).hexdigest()
    for ln in ledger.read_text(errors="replace").splitlines() if ledger.is_file() else []:
        try:
            e = json.loads(ln)
            if e["status"] == "unconfirmed" and e["repo"] == repo and (e["body_sha256"] == sha or similar(title, e["title"])):
                return True
        except (ValueError, KeyError, TypeError, AttributeError):
            continue
    return False


def listed_issues(out: str) -> list:
    """The `gh issue list --json number,title,state` answer; ValueError unless it is a complete list of issues."""
    issues = json.loads(out)
    if not isinstance(issues, list) or not all(
            isinstance(i, dict) and isinstance(i.get("title"), str) and type(i.get("number")) is int
            and i["number"] > 0 and i.get("state") in ("OPEN", "CLOSED") for i in issues):
        raise ValueError("not a list of issues")
    return issues


def log(ledger: Path, status: str, repo: str, title: str, url: str, body: str) -> None:
    ledger.parent.mkdir(parents=True, exist_ok=True)
    with ledger.open("a") as f:
        f.write(json.dumps({"ts": int(time.time()), "status": status, "repo": repo, "title": title, "url": url,
                            "body_sha256": hashlib.sha256(body.encode()).hexdigest()}) + "\n")


OFFER_PR = ("share_learning: to propose it as a skill edit instead, draft a LOCAL PR (never pushed): "
            "learning_to_pr.py --file <lesson> --target <skill-file>")


def main(argv: list | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--text")
    src.add_argument("--file")
    ap.add_argument("--title")
    ap.add_argument("--repo", default=os.environ.get("PERUN_UPSTREAM", SELF_REPO))
    ap.add_argument("--approve", action="store_true", help="release an `ask`-mode draft (needs a TTY and a typed yes)")
    ap.add_argument("--send", action="store_true", help="file in `auto` mode; without it the output is a dry run")
    ap.add_argument("--allow-repo", help="OWNER/NAME of a non-default upstream; must equal the target repo")
    a = ap.parse_args(argv)
    try:
        import perun_policy  # sibling skill; absent -> the safe default, `ask`
        mode = perun_policy.load()["share_learnings"]
    except ImportError:
        mode = "ask"
    except ValueError as e:
        print(f"share_learning: {e}", file=sys.stderr)
        return 2
    if a.repo != SELF_REPO and a.repo != a.allow_repo:
        print(f"share_learning: repo {a.repo} not allowed; pass --allow-repo {a.repo} to target it", file=sys.stderr)
        return 2
    ledger = Path(os.environ.get("PERUN_LEDGER", ".perun/shared-learnings.jsonl"))
    if mode == "off":
        print("share_learning: policy share_learnings=off; nothing shared")
        return 0
    raw = a.text if a.text is not None else Path(a.file).read_text()
    root = Path(os.environ.get("BANLIST_DIR") or subprocess.run(
        ["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True).stdout.strip() or ".")
    if mode == "auto" and not (root / ".banlist.local.txt").is_file():
        print("share_learning: auto needs a complete banlist: .banlist.local.txt is missing", file=sys.stderr)
        return 2
    pats = banlist(root)
    body = generalize(raw.strip(), pats)
    title = generalize(a.title or body.splitlines()[0][:80] if body else "", pats).strip()
    if not title or not body:
        print("share_learning: empty lesson or title", file=sys.stderr)
        return 2
    body += f"\n\n_Provenance: Perun {perun_version()}, policy share_learnings={mode}, shared via share_learning.py._"
    with tempfile.TemporaryDirectory() as d:
        tf, bf = Path(d, "t"), Path(d, "b")
        tf.write_text(title)
        bf.write_text(body)
        pc = subprocess.run(["bash", str(HERE / "prefile_check.sh"), str(tf), str(bf)],
                            capture_output=True, text=True, env={**os.environ, "BANLIST_DIR": str(root)})
    if pc.returncode != 0:
        print(pc.stderr.strip(), file=sys.stderr)
        log(ledger, "refused", a.repo, "", "", body)  # title withheld: it just failed the privacy gate
        return 1 if pc.returncode == 1 else 2
    draft = f"TITLE: {title}\n\n{body}"
    if mode == "ask":
        tty = sys.stdin.isatty()
        print(f"share_learning: policy ask; draft below{', re-run with --approve to file' if tty else ''}\n{draft}")
        if not tty:  # no terminal (agent session): hand the human a prefilled link, never file
            link = f"https://github.com/{a.repo}/issues/new?" + urllib.parse.urlencode({"title": title, "body": body})
            if len(link) > MAX_LINK_CHARS:
                link = f"https://github.com/{a.repo}/issues/new"
                print(f"share_learning: draft too long for a prefilled link; open {link} and paste the title and body above")
            else:
                print(f"share_learning: no terminal; open this link to review and file it yourself:\n{link}")
            print(OFFER_PR, file=sys.stderr)
            return 3
        if not a.approve:
            print(OFFER_PR, file=sys.stderr)
            return 3
        if input("Type yes to file this issue: ").strip() != "yes":
            print("share_learning: --approve needs an interactive terminal and a typed yes; not filed", file=sys.stderr)
            return 3
    elif not a.send:
        print(f"share_learning: dry run (pass --send to file); draft:\n{draft}")
        print(OFFER_PR, file=sys.stderr)
        return 0
    rate = Path(os.environ.get("PERUN_RATE_FILE", str(Path.home() / ".perun" / "share-rate.jsonl")))
    if mode != "auto":
        return file_issue(a.repo, title, body, mode, ledger, rate)
    import fcntl  # POSIX only, needed only to file without a human
    rate.parent.mkdir(parents=True, exist_ok=True)
    with open(f"{rate}.lock", "a") as lock:  # held from the limit check until this run is counted
        fcntl.flock(lock, fcntl.LOCK_EX)
        return file_issue(a.repo, title, body, mode, ledger, rate)


def file_issue(repo: str, title: str, body: str, mode: str, ledger: Path, rate: Path) -> int:
    """Check the hold and the daily limit, search for a duplicate, create the issue and record the outcome.
    The text is already generalized and, in `ask` mode, approved. Returns main()'s exit code."""
    if held(ledger, repo, title, body):
        print(f"share_learning: an earlier attempt to file this is not confirmed; not filing. Look for it in {repo}; "
              f"if it is not there, remove its `unconfirmed` line from {ledger} and run again", file=sys.stderr)
        return 2
    if mode == "auto" and auto_shares_today(rate) >= MAX_AUTO_PER_DAY:
        print(f"share_learning: rate limit, {MAX_AUTO_PER_DAY} auto-shares per day reached; not filed", file=sys.stderr)
        return 2
    try:
        from gh_rest import cert_retry  # sibling skill; absent -> no retry
    except ImportError:
        def cert_retry(cmd):
            return subprocess.run(cmd, capture_output=True, text=True)
    gh = os.environ.get("GH", "gh")
    ls = cert_retry([gh, "issue", "list", "--repo", repo, "--state", "all", "--search", title,
                     "--json", "number,title,state", "--limit", "50"])
    if ls.returncode != 0:
        print(f"share_learning: gh issue list failed ({ls.stderr.strip()}); not filing", file=sys.stderr)
        return 2
    try:
        dup = next((i for i in listed_issues(ls.stdout) if similar(title, i["title"])), None)
    except ValueError:
        print("share_learning: unreadable gh output; not filing", file=sys.stderr)
        return 2
    if dup:
        print(f"share_learning: duplicate of #{dup['number']} ({dup['state']}); not filed")
        log(ledger, "duplicate", repo, title, str(dup["number"]), body)
        return 0
    cr = cert_retry([gh, "issue", "create", "--repo", repo, "--title", title, "--body", body])
    if cr.returncode != 0:
        print(f"share_learning: gh issue create failed ({cr.stderr.strip()})", file=sys.stderr)
        log(ledger, "failed", repo, title, "", body)
        return 2
    url = cr.stdout.strip()
    target = repo if repo.count("/") == 2 else f"{os.environ.get('GH_HOST') or 'github.com'}/{repo}"
    confirmed = re.fullmatch(rf"https://{re.escape(target)}/issues/[1-9][0-9]*", url, re.I)
    log(ledger, "created" if confirmed else "unconfirmed", repo, title, url if confirmed else "", body)
    if mode == "auto":
        rate.parent.mkdir(parents=True, exist_ok=True)
        with rate.open("a") as f:
            f.write(f"{int(time.time())}\n")
    if not confirmed:
        print(f"share_learning: gh issue create gave no single issue address for {repo}; recorded as not confirmed. "
              f"Look there before filing it again" + (f". gh answered {url[:200]!r}: if that is your company's GitHub, set GH_HOST to its "
              f"host name for the next one" if url else ""), file=sys.stderr)
        return 2
    print(f"share_learning: filed {url}")
    print(OFFER_PR, file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
