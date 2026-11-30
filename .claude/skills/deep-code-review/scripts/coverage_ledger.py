#!/usr/bin/env python3
"""coverage_ledger.py — two read-only checks: findings coverage, and (`--scorecard`) a measured-rows validator.

Mode 1, `coverage_ledger.py [--domains SPEC] <findings.json>`: the mechanical form of method.md's coverage ledger. Every
assigned domain (default A-T and W; SPEC like `A-F,W`) needs a row. `scanned` passes; `partial` and `not-scanned` need a
non-empty `note` (why: declined or blocked); `not-applicable` needs non-empty `probe` and `fact`. An optional `units` list
(fan-out manifest rows: id, status, finder, lead_read, note) follows the same rule: `scanned` needs a finder and lead_read
true, any other status needs a note. Any row that is not fully scanned makes the run incomplete, so the top-level
`incomplete_reason` must then be non-empty (a consumer must be able to tell a clean run from a partial one).
Output: {"ok": bool, "errors": [str], "incomplete": bool}.

Mode 2, `coverage_ledger.py --scorecard FILE [--base REF] [--max-commits N] [--max-days N]`: validates a per-repo
`.perun/scorecard.json` ({"version": 1, "rows": [...]}). Row fields: id (kebab-case, unique), why, unit, instrument (a
shell command printing one number; this script never runs it), value (number or null), sha (40-hex, null when value is
null), date (YYYY-MM-DD, null when value is null), floor, target, direction (`higher` | `lower`; higher needs
floor <= target, lower needs floor >= target), floor_change (`YYYY-MM-DD <reason>`); optional importance (int 1-5) and
owner (str); other keys are ignored. Row state: UNMEASURED when value is null or the row is stale (sha not an ancestor of
HEAD; any git call failing, so a non-repo or unknown sha fails closed; or sha more than --max-commits (default 200)
commits behind HEAD AND dated more than --max-days (default 14) days ago); FAIL when value is past its floor (even if
stale); below target when not past the floor but short of the target; else PASS. Verdict = worst state:
FAIL > below target > UNMEASURED > PASS. Errors (exit 1): any schema error (empty rows, duplicate id, bad direction,
floor/target order, undated floor_change, ...), any FAIL row, an unrecorded floor loosening, an unresolvable --base.
With --base, each id also in the base copy of the file (`git show REF:./file`; absent at base = new file, skipped) may
not loosen its floor or target (direction changed, or higher: value down, lower: value up) unless its floor_change
date is later than the base's; a row at base but gone at head fails unless a changelog.d fragment (not already at base)
has a `scorecard-row-drop: <id> <reason>` line.
Output: {"ok", "errors", "incomplete", "verdict", "rows": [{"id", "state"}]}; incomplete = any UNMEASURED row.

Exit 0 when ok, 1 on any error, 2 on unreadable input, a bad SPEC or bad usage. Side effects: none (read-only git calls).
"""
import datetime, glob, json, os, re, subprocess, sys

STATUS = ("scanned", "partial", "not-scanned", "not-applicable")


def _s(v):
    return isinstance(v, str) and bool(v.strip())


def parse_domains(spec):
    out = []
    for part in spec.split(","):
        m = re.fullmatch(r"([A-Z])(?:-([A-Z]))?", part.strip())
        if not m or (m[2] and m[2] < m[1]):
            raise ValueError(spec)
        out += [chr(c) for c in range(ord(m[1]), ord(m[2] or m[1]) + 1)]
    return out


def check(doc, domains):
    """Return (errors, incomplete) for a findings document and the list of assigned domain letters."""
    errs, incomplete = [], False
    cov, units = doc.get("coverage"), doc.get("units", [])
    if not isinstance(cov, dict):
        return ["coverage map missing"], True
    for d in domains:
        r = cov.get(d)
        if not isinstance(r, dict):
            errs.append(f"{d}: no coverage row")
            incomplete = True
            continue
        st = r.get("status")
        if st not in STATUS:
            errs.append(f"{d}: status must be one of {list(STATUS)}")
        elif st == "not-applicable" and not (_s(r.get("probe")) and _s(r.get("fact"))):
            errs.append(f"{d}: not-applicable needs probe and fact")
        elif st in ("partial", "not-scanned") and not _s(r.get("note")):
            errs.append(f"{d}: {st} needs a note saying why")
        incomplete = incomplete or st in ("partial", "not-scanned")
    if not isinstance(units, list):
        errs.append("units must be a list")
        incomplete, units = True, []
    for u in units:
        u = u if isinstance(u, dict) else {}
        uid, st = u.get("id", "?"), u.get("status")
        if st == "scanned":
            if not (_s(u.get("finder")) and u.get("lead_read") is True):
                errs.append(f"unit {uid}: scanned needs finder and lead_read true")
                incomplete = True
        else:
            incomplete = True
            if not _s(u.get("note")):
                errs.append(f"unit {uid}: {st or 'no status'} needs a note saying why")
    if incomplete and not _s(doc.get("incomplete_reason")):
        errs.append("incomplete run needs incomplete_reason")
    return errs, incomplete


ORDER = ("FAIL", "below target", "UNMEASURED", "PASS")  # worst first
_num = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool)


def _git(d, *a):
    try:
        r = subprocess.run(["git", "-C", d, *a], capture_output=True, text=True)
    except OSError:
        return 1, ""
    return r.returncode, r.stdout


def _date(v):
    try:
        return datetime.date.fromisoformat(v) if isinstance(v, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", v) else None
    except ValueError:
        return None


def _row_errors(r, i):
    """Schema errors for one scorecard row; i is its position, used when the id is unusable."""
    rid = r.get("id")
    w = f"row {rid if _s(rid) else i}"
    e = []
    if not (isinstance(rid, str) and re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", rid)):
        e.append(f"{w}: id must be kebab-case")
    e += [f"{w}: {k} must be a non-empty string" for k in ("why", "unit", "instrument") if not _s(r.get(k))]
    v, sha, date = r.get("value"), r.get("sha"), r.get("date")
    if v is not None and not _num(v):
        e.append(f"{w}: value must be a number or null")
    elif v is None:
        if sha is not None or date is not None:
            e.append(f"{w}: sha and date must be null when value is null")
    else:
        if not (isinstance(sha, str) and re.fullmatch(r"[0-9a-f]{40}", sha)):
            e.append(f"{w}: sha must be 40 hex chars")
        if not _date(date):
            e.append(f"{w}: date must be YYYY-MM-DD")
    fl, tg, d = r.get("floor"), r.get("target"), r.get("direction")
    e += [f"{w}: {k} must be a number" for k, x in (("floor", fl), ("target", tg)) if not _num(x)]
    if d not in ("higher", "lower"):
        e.append(f"{w}: direction must be higher or lower")
    elif _num(fl) and _num(tg) and (fl > tg if d == "higher" else fl < tg):
        e.append(f"{w}: {d} needs floor {'<=' if d == 'higher' else '>='} target")
    fc = r.get("floor_change")
    if not (isinstance(fc, str) and _date(fc[:10]) and fc[10:11] == " " and fc[11:].strip()):
        e.append(f"{w}: floor_change must be 'YYYY-MM-DD <reason>'")
    imp = r.get("importance")
    if imp is not None and not (isinstance(imp, int) and not isinstance(imp, bool) and 1 <= imp <= 5):
        e.append(f"{w}: importance must be an int 1-5")
    if r.get("owner") is not None and not isinstance(r["owner"], str):
        e.append(f"{w}: owner must be a string")
    return e


def _stale(r, d, max_commits, max_days):
    rc, _ = _git(d, "merge-base", "--is-ancestor", r["sha"], "HEAD")
    if rc:
        return True
    rc, out = _git(d, "rev-list", "--count", f"{r['sha']}..HEAD")
    if rc or not out.strip().isdigit():
        return True
    return int(out) > max_commits and (datetime.date.today() - _date(r["date"])).days > max_days


def _state(r, stale):
    v, fl, tg, hi = r["value"], r["floor"], r["target"], r["direction"] == "higher"
    if v is None:
        return "UNMEASURED"
    if (v < fl) if hi else (v > fl):
        return "FAIL"
    if stale:
        return "UNMEASURED"
    return "below target" if ((v < tg) if hi else (v > tg)) else "PASS"


def _ratchet(rows, d, base, name):
    rc, _ = _git(d, "rev-parse", "--verify", "--quiet", f"{base}^{{commit}}")
    if rc:
        return [f"--base {base} does not resolve to a commit"]
    rc, txt = _git(d, "show", f"{base}:./{name}")
    if rc:
        return []  # absent at base: a new file, nothing to ratchet against
    try:
        old = {r["id"]: r for r in json.loads(txt)["rows"]}
    except (ValueError, KeyError, TypeError):
        return [f"{name} at {base} is unreadable"]
    errs = []
    top = _git(d, "rev-parse", "--show-toplevel")[1].strip()
    for r in rows:
        o = old.get(r["id"])
        if not isinstance(o, dict) or not _num(o.get("floor")):
            continue
        hi, flip = r["direction"] == "higher", o.get("direction") != r["direction"]
        for k in ("floor", "target"):
            if flip or (_num(o.get(k)) and (r[k] < o[k] if hi else r[k] > o[k])):
                od, nd = str(o.get("floor_change"))[:10], r["floor_change"][:10]
                if r["floor_change"] == o.get("floor_change") or (_date(od) and nd <= od):
                    errs.append(f"{r['id']}: {k} loosened vs {base} without a floor_change dated after {od}")
    txt = "".join(open(f, encoding="utf-8", errors="replace").read() for f in glob.glob(os.path.join(top, "changelog.d", "*.md"))) if top else ""
    for rid in sorted(set(old) - {r["id"] for r in rows}):
        mark = f"scorecard-row-drop: {rid} "
        grc = _git(d, "grep", "-qF", "--", mark, base, "--", ":(top)changelog.d")[0]
        if grc not in (0, 1):  # rc 1 = no match; anything else is a git error: fail closed
            errs.append(f"{rid}: could not search {base} for the scorecard-row-drop marker (git rc {grc})")
            continue
        if grc == 0 or not re.search(r"^[-*+> ]*" + re.escape(mark) + r"\S", txt, re.M):
            errs.append(f"{rid}: row dropped vs {base} without a changelog.d 'scorecard-row-drop: {rid} <reason>' line")
    return errs


def check_scorecard(doc, path, base=None, max_commits=200, max_days=14):
    """Return (errors, verdict, rows) for a scorecard document read from `path` (git runs in its directory)."""
    rows = doc.get("rows")
    errs = [] if doc.get("version") == 1 else ["version must be 1"]
    if not isinstance(rows, list) or not rows:
        return errs + ["rows must be a non-empty list"], None, []
    seen = set()
    for i, r in enumerate(rows):
        r = r if isinstance(r, dict) else {}
        errs += _row_errors(r, i)
        if r.get("id") in seen:
            errs.append(f"duplicate id {r['id']}")
        seen.add(r.get("id"))
    if errs:
        return errs, None, []
    d = os.path.dirname(os.path.abspath(path))
    out = [{"id": r["id"], "state": _state(r, r["value"] is not None and _stale(r, d, max_commits, max_days))} for r in rows]
    errs += [f"{o['id']}: value past floor" for o in out if o["state"] == "FAIL"]
    if base is not None:
        errs += _ratchet(rows, d, base, os.path.basename(path))
    return errs, min((o["state"] for o in out), key=ORDER.index), out


def scorecard_main(args):
    opts, path = {"--base": None, "--max-commits": 200, "--max-days": 14}, None
    try:
        for k, v in zip(args[::2], args[1::2] + [None] * (len(args) % 2)):
            if k == "--scorecard":
                path = v
            elif k == "--base":
                opts[k] = v
            elif k in opts:
                opts[k] = int(v)
            else:
                raise ValueError(k)
            if v is None:
                raise IndexError(k)
        with open(path, encoding="utf-8") as fh:
            doc = json.load(fh)
        if not isinstance(doc, dict):
            raise ValueError
    except (IndexError, OSError, ValueError, TypeError) as e:
        print(f"usage: coverage_ledger.py --scorecard FILE [--base REF] [--max-commits N] [--max-days N] ({type(e).__name__})", file=sys.stderr)
        return 2
    errs, verdict, rows = check_scorecard(doc, path, opts["--base"], opts["--max-commits"], opts["--max-days"])
    inc = any(r["state"] == "UNMEASURED" for r in rows)
    print(json.dumps({"ok": not errs, "errors": errs, "incomplete": inc, "verdict": verdict, "rows": rows}, indent=2))
    return 1 if errs else 0


def main(argv):
    args, spec = argv[1:], "A-T,W"
    if "--scorecard" in args:
        return scorecard_main(args)
    if args[:1] == ["--domains"]:
        spec, args = (args[1:2] or [""])[0], args[2:]
    try:
        domains = parse_domains(spec)
        with open(args[0], encoding="utf-8") as fh:
            doc = json.load(fh)
        if not isinstance(doc, dict) or len(args) != 1:
            raise ValueError
    except (IndexError, OSError, ValueError, TypeError) as e:
        print(f"usage: coverage_ledger.py [--domains SPEC] <findings.json> ({type(e).__name__})", file=sys.stderr)
        return 2
    errs, inc = check(doc, domains)
    print(json.dumps({"ok": not errs, "errors": errs, "incomplete": inc}, indent=2))
    return 1 if errs else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
