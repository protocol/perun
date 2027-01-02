#!/usr/bin/env python3
"""Weekly value receipt: a one-screen plain-English card from GitHub, local git and existing token/spend scripts.

Usage: weekly_receipt.py [--days 7] [--repo DIR] [--session JSONL] [--baseline TOKENS_PER_PR]
                         [--spend EXPORT] [--findings FILE] [--holds FILE]

Every line names its source. Anything not supplied or not readable prints "unknown", never a guess.
Merged pull requests, lead time and gate pass rate stand next to the --days before. They are read from the GitHub
repository of --repo's origin with your own `gh` login (read-only), through agentic-delivery's pipeline_hub.py.
Opt-in primitive: nothing calls it automatically except `/perun:perun-run` at its end, and no tool writes the
--findings / --holds files for you (one finding / hold per non-blank line). Below the card stand at most six lines
from the local records of this project (deep-code-review value_line.py; off with PERUN_VALUE_LINE=off). Exit 0 always except bad arguments.
"""
import argparse
import json
import subprocess
import sys
from decimal import Decimal
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import token_report as tr  # noqa: E402

HERE = Path(__file__).resolve().parent
SPEND = HERE.parent.parent / "agentic-delivery/scripts/spend_report.py"  # sibling skill; absent -> "unknown"
sys.path.append(str(SPEND.parent))
try:
    import pipeline_hub as hub  # noqa: E402
    hub.window_stats
except (ImportError, AttributeError):  # sibling skill absent or from an older release: the GitHub values are unknown
    hub = None
sys.path.append(str(HERE.parent.parent / "deep-code-review/scripts"))
try:
    import value_line  # noqa: E402
except ImportError:  # sibling skill absent or older: no recorded reviews
    value_line = None


def _run(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    return r.stdout if r.returncode == 0 else None


def count_lines(path, flag):
    """Non-blank lines of the file, or a str: why the count is unknown."""
    if not path:
        return f"no {flag} file"
    try:
        return sum(1 for ln in Path(path).read_text(encoding="utf-8").splitlines() if ln.strip())
    except (OSError, UnicodeError):
        return f"{flag} file not readable"


def window_since(days):
    return datetime.now(timezone.utc) - timedelta(days=days)


def session_tokens(session, days):
    """Input-equivalent + output tokens (main + subagents), the same measure token_ratchet uses, or a str: why it is unknown."""
    if not session:
        return "no --session log"
    try:
        return tr.report_weighted_tokens(tr.build_report(session, window_since(days)))
    except (OSError, ValueError, KeyError):
        return "--session log not readable"


def spend_total(path):
    """Sum of spend_report.py --json totals plus count of unpriced rows, or a str: why it is unknown."""
    if not path:
        return "no --spend export"
    out = _run([sys.executable, str(SPEND), path, "--json"])
    try:
        d = json.loads(out)
        return sum((Decimal(v["total"]) for v in d.values()), Decimal(0)), sum(v["unpriced_rows"] for v in d.values())
    except (TypeError, ValueError, KeyError):
        return "--spend export not readable"


def github_windows(repo, days, get=None):
    """(slug, [the last `days` days, the `days` before]) as `pipeline_hub.window_stats` returns them. Without a slug
    (no sibling skill, no github.com origin) nothing is called and every value is that reason. `get` defaults to
    `gh api` with a 20 s limit per read."""
    slug = hub.pp._repo_slug(repo) if hub else None
    if not slug:
        why = "no github.com remote" if hub else "agentic-delivery is missing or older than this card"
        return None, [{"merged": why, "runs": why}] * 2
    now, span = datetime.now(timezone.utc), timedelta(days=days)
    windows = [tuple(t.strftime("%Y-%m-%dT%H:%M:%SZ") for t in pair)
               for pair in ((now - span, now), (now - 2 * span, now - span - timedelta(seconds=1)))]
    return slug, hub.window_stats(slug, windows, get or (lambda path, params=None: hub.gh_get(path, params, 20)))


def compared(windows, key, days, show, before=None):
    """"<value now> (N days before: <value>)". A str value is the reason it is unknown; when the current value is
    unknown there is nothing to compare, so only that is shown. `before` formats the older value (default `show`)."""
    new, old = (w[key] for w in windows)
    if isinstance(new, str):
        return f"unknown ({new})"
    old = f"unknown ({old})" if isinstance(old, str) else (before or show)(old)
    return f"{show(new)} ({days} days before: {old})"


def lead_time(m):
    return hub.pp.fmt(m["open_to_merge_p50_s"]) if m["prs"] else "none merged"


def pass_rate(runs, tail=""):
    passed, total = runs[0], sum(runs)
    if not total:
        return "no finished runs on pull requests"
    return f"{passed * 100 / total:.0f}%, {passed} of {total}{tail}"


def card(a, get=None):
    """The card as text. `get(path, params)` replaces the GitHub read (tests)."""
    slug, windows = github_windows(a.repo, a.days, get)
    prs = tr.pr_count(window_since(a.days), a.repo)
    toks = session_tokens(a.session, a.days)
    spend = spend_total(a.spend)
    findings, holds = count_lines(a.findings, "--findings"), count_lines(a.holds, "--holds")
    u = lambda v: f"unknown ({v})" if isinstance(v, str) else v  # noqa: E731
    if isinstance(toks, str):
        per, shown = None, u(toks)
    elif not prs:
        per, shown = None, "unknown (no merge commit counted in git)"
    else:
        per = int(toks / prs)
        shown = f"{per:,} (merge commits in git: {prs})"
    if per is None or not a.baseline:
        vs = "unknown (needs session tokens, at least 1 merge commit in git and --baseline)"
    else:
        vs = f"{(per - a.baseline) * 100 // a.baseline:+d}% vs baseline {a.baseline:,} (ESTIMATE: one session log, not every session)"
    sp = u(spend) if isinstance(spend, str) else f"${spend[0]} ({spend[1]} unpriced rows excluded)"
    merged = windows[0]["merged"]
    if isinstance(merged, str):  # a squash merge leaves no merge commit: git's count is a lower bound, and 0 says nothing
        landed, source = f"at least {prs}" if prs else f"unknown ({merged})", "git, merge commits only"
    else:
        landed = compared(windows, "merged", a.days, lambda m: m["prs"])
        source = f"GitHub, {slug}, all authors, any target branch"
    lead = compared(windows, "merged", a.days,
                    lambda m: lead_time(m) + (" median, opened to merged" if m["prs"] else ""), lead_time)
    gates = compared(windows, "runs", a.days, lambda r: pass_rate(r, " finished runs on pull requests"), pass_rate)
    own = value_line.week(a.repo, a.days) if value_line else []
    text = "\n".join([
        f"Perun weekly receipt - last {a.days} days",
        f"PRs landed:         {landed}   [source: {source}]",
        f"PR lead time:       {lead}   [source: the same pull requests]",
        f"Gate pass rate:     {gates}   [source: GitHub Actions]",
        f"Review findings:    {u(findings)}   [source: --findings file, one per line]",
        f"Tokens per PR:      {shown}; {vs}   [source: token_report.py]",
        f"Spend:              {sp}   [source: spend_report.py on your export]",
        f"Heavy-job holds:    {u(holds)}   [source: --holds file, one per line]",
        "unknown = no data supplied or readable; nothing here is guessed.",
    ])
    if not a.findings and any(ln.startswith("Reviews recorded") for ln in own):  # the record answers that line
        text = "\n".join(ln for ln in text.split("\n") if not ln.startswith("Review findings:"))
    return "\n".join([text, "", *own]) if own else text


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--days", type=int, default=7)
    ap.add_argument("--repo", default=".")
    ap.add_argument("--session")
    ap.add_argument("--baseline", type=int)
    ap.add_argument("--spend")
    ap.add_argument("--findings")
    ap.add_argument("--holds")
    a = ap.parse_args(argv)
    if a.days <= 0:
        print("weekly_receipt: --days must be > 0", file=sys.stderr)
        return 2
    print(card(a))
    return 0


if __name__ == "__main__":
    sys.exit(main())
