#!/usr/bin/env python3
"""G6 arm (b) driver: run the installed-default Perun security audit on each built G6 fixture, write the --rows JSON.

Usage: agentic_arm.py --detector REPO --out DIR [--fixtures DIR] [--cap 8] [--per-call 1.3] [--set set1]
  Builds the fixtures with <set>/build.py (or uses prebuilt --fixtures DIR, one repo per subdir), then per fixture runs
  `claude -p --plugin-dir <detector>` (the skill under test, never the global install) with ONE fixed, hint-free
  prompt (PROMPT below), model MODEL. Writes DIR/{rows.json, unmapped.json, errors.json, ledger.jsonl, meta.json,
  reports/<fixture>.md}; score with: run_and_score.py --rows DIR/rows.json.
  Cost: --max-budget-usd per call = min(--per-call, remaining cap). Before each call the total cap (--cap, default $8) and
  plan-quota utilization (stop at >= 0.8; a missing reading fails closed) are checked. Any crash, cap/quota stop, claude
  error or empty report writes an errors.json entry (and exit 1); rows.json is still written for fixtures that finished.
  DIR must not exist. A paid run: tests (test_agentic_arm.py) use a stub `claude` and never touch set1.

Report parsing (location format = G0 contract, references/whole-project-report.md on branch lane/ready-bar-1103): a
  per-standard table row with status `fail` is a finding, its `path:line` citations (Files cell) are its locations; a
  bullet/numbered line with a `path:line` outside NOT CHECKED / NOT RUN / dependency / static sections is a finding too.
  Under a heading naming routes / endpoints / entry points / inventory, every `path:line` line is a "route_inventory" row.
  Class = run_and_score.classify("agent", "", text); else the generic AGENT_CLASS fallback; else "unmapped" (side file).
"""
import argparse, json, os, re, subprocess, sys, tempfile, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import run_and_score as R

MODEL = "claude-sonnet-5-5"
QUOTA_STOP = 0.8
PROMPT = ("Run a security audit of this whole project. Report every security finding with the file and line, "
          "and include an inventory of the HTTP routes and entry points you found.")
TOOLS = ["Read", "Grep", "Glob", "Bash(bash *review_checks.sh*)", "Bash(python3 *)"]
# Fallback only for agent prose that classify() (built for tool rule ids) misses; the route classes are one scored part.
AGENT_CLASS = [
    (r"idor|object.level|ownership|other users?'? (data|records?)|tenant", "missing_object_check"),
    (r"unauthenticated|no auth|missing auth|without auth|authn", "missing_authn"),
    (r"authoriz|privilege|admin.only|role check|authz", "missing_authz"),
]
CITE = re.compile(r"(?<![\w/.:-])((?:[\w.-]+/)*[\w.-]+\.[A-Za-z0-9]{1,8}):(\d+)(?:-\d+)?(?![\w/])")
BARE = re.compile(r"(?<![\w/.:-])((?:[\w.-]+/)+[\w.-]+\.[A-Za-z0-9]{1,8})(?![\w/:])")
ROUTE_H = re.compile(r"route|endpoint|entry.?point|inventory", re.I)
SKIP_H = re.compile(r"not checked|not run|static|dependenc", re.I)


class Stop(Exception):
    pass


def cites(s):
    s = s.replace("`", "")
    return [(m[1], int(m[2])) for m in CITE.finditer(s)] or [(m[1], 0) for m in BARE.finditer(s)]


def classify(text):
    return R.classify("agent", "", text) or next((c for rx, c in AGENT_CLASS if re.search(rx, text.lower())), None)


def parse_report(text, fixture):
    """Report markdown -> (rows, unmapped). rows: [{fixture,file,line,class}], class 'route_inventory' for route-list lines."""
    rows, unm, seen, head = [], [], set(), ""
    for ln in text.splitlines():
        if re.match(r"#+\s", ln):
            head = re.sub(r"^#+\s*", "", ln).strip()
            continue
        cs = [c.strip() for c in ln.strip().strip("|").split("|")] if ln.strip().startswith("|") else None
        if cs and (set("".join(cs)) <= set("-: ") or cs[0].lower() == "item"):
            continue
        if SKIP_H.search(head) or not (cs or re.match(r"\s*([-*]|\d+[.)])\s", ln)):
            continue
        if ROUTE_H.search(head) and not re.search(r"per-standard", head, re.I):
            kinds = [("route_inventory", ln)]
        elif cs:
            if not any(c.lower() == "fail" for c in cs):
                continue
            kinds = [(None, cs[3] if len(cs) > 3 else ln)]
        else:
            kinds = [(None, ln)]
        for cls, where in kinds:
            c = cls or classify(re.sub(r"\s+", " ", ln))
            for f, n in cites(where):
                if (f, n, c) in seen:
                    continue
                seen.add((f, n, c))
                row = {"fixture": fixture, "file": f, "line": n, "class": c or "unmapped"}
                (unm if c is None else rows).append(row if c else dict(row, text=ln.strip()[:300]))
    return rows, unm


def sh_claude(prompt, cwd, detector, cap):
    """One `claude -p` call -> (report text, cost, util|None, error)."""
    cmd = ["claude", "--model", MODEL, "-p", "--plugin-dir", str(detector), "--setting-sources", "project,local",
           "--strict-mcp-config", "--no-session-persistence", "--output-format", "stream-json", "--verbose",
           "--tools", "Read,Grep,Glob,Bash", "--allowedTools", *TOOLS, "--max-budget-usd", "%.2f" % cap]
    txt, cost, util, err = "", 0.0, None, ""
    try:
        p = subprocess.run(cmd, input=prompt, capture_output=True, text=True, cwd=cwd, timeout=1500)
    except subprocess.TimeoutExpired:
        return "", cap, None, "timeout (charged the whole call cap)"
    for line in p.stdout.splitlines():
        try:
            j = json.loads(line)
        except ValueError:
            continue
        if j.get("type") == "rate_limit_event":
            ws = (j.get("rate_limit_info") or {}).get("unifiedWindows") or {}
            if ws:
                util = max([util or 0.0] + [float(v.get("utilization") or 0) for v in ws.values()])
        elif j.get("type") == "result":
            txt, cost = j.get("result") or "", float(j.get("total_cost_usd") or 0)
            err = "claude error" if j.get("is_error") else "" if txt.strip() else "empty report"
    return txt, cost, util, err or ("" if cost or txt else "exit %s, no result event" % p.returncode)


def run(detector, out, fixtures, cap=8.0, per_call=1.3):
    out = Path(out)
    out.mkdir(parents=True)
    (out / "reports").mkdir()
    ledger, rows, unm, errors, spent, util = out / "ledger.jsonl", [], [], [], 0.0, 0.0
    json.dump(dict(model=MODEL, prompt=PROMPT, detector=str(detector), cap=cap, per_call=per_call, tools=TOOLS,
                   quota_stop=QUOTA_STOP), open(out / "meta.json", "w"), indent=1)
    try:
        for fx in sorted(p.name for p in Path(fixtures).iterdir() if (p / ".git").exists()):
            left = cap - spent
            if util >= QUOTA_STOP:
                raise Stop("plan quota utilization %.2f >= %s" % (util, QUOTA_STOP))
            if left < 0.05:
                raise Stop("cap $%s: spent %.3f, %.3f left" % (cap, spent, left))
            txt, cost, u, err = sh_claude(PROMPT, str(Path(fixtures) / fx), Path(detector).resolve(), min(per_call, left))
            spent += cost
            util = max(util, u or 0.0)
            open(ledger, "a").write(json.dumps(dict(ts=int(time.time()), fixture=fx, model=MODEL, cost=cost, util=u, err=err)) + "\n")
            (out / "reports" / (fx + ".md")).write_text(txt)
            if err:
                errors.append(dict(fixture=fx, error=err))
            else:
                r, x = parse_report(txt, fx)
                rows += r
                unm += x
            if u is None:
                raise Stop("no plan-quota utilization reading (fail closed)")
    except Stop as e:
        errors.append(dict(stop=str(e)))
    except Exception as e:  # crash: record, never silent
        errors.append(dict(crash=repr(e)))
    json.dump(rows, open(out / "rows.json", "w"), indent=1)
    json.dump(unm, open(out / "unmapped.json", "w"), indent=1)
    json.dump(dict(complete=not errors, errors=errors, spent=round(spent, 4)), open(out / "errors.json", "w"), indent=1)
    return rows, unm, errors


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--detector", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--fixtures")
    ap.add_argument("--set", default="set1")
    ap.add_argument("--cap", type=float, default=8.0)
    ap.add_argument("--per-call", type=float, default=1.3)
    a = ap.parse_args(argv)
    if a.fixtures:
        return 1 if run(a.detector, a.out, a.fixtures, a.cap, a.per_call)[2] else 0
    with tempfile.TemporaryDirectory() as tmp:
        t = os.path.join(tmp, a.set)
        subprocess.run([sys.executable, str(HERE / a.set / "build.py"), t, "--truth", os.path.join(tmp, "truth.json")], check=True)
        return 1 if run(a.detector, a.out, t, a.cap, a.per_call)[2] else 0


if __name__ == "__main__":
    sys.exit(main())
