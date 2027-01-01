#!/usr/bin/env python3
"""redos_map.py DIR -- regular expressions in JS/TS server files that are measured to be slow (CWE-1333). Report-only, stdlib plus `node`.

Usage: python3 -I redos_map.py DIR

Rows are `file<TAB>line<TAB>rule<TAB>message`; stderr gets one summary line. Two rules:
- `redos-backtracking`: an input of at most 64 characters takes 20 ms or more (exponential or a very high degree);
- `redos-polynomial`: the time grows about with the cube of the length or faster between 256 and 512 characters.
Every row was measured: an input is built from the repeated parts of the pattern and run against the real expression in `node`,
each run under a hard time limit, so nothing is reported from the shape of the pattern alone. A row names the sender when the same
file visibly passes request data to the expression; otherwise it is a lead. A length limit before the match is honoured: the input
is never longer than it. `node` starts without NODE_OPTIONS and NODE_PATH, so nothing from the shell or the scanned tree is loaded.
Files over 300 KB or with a line over 5,000 characters are not read, and reading stops after 30 s; the not-checked row
names the files left out. A text that `node` refuses as a pattern is not one and gives no row.
SILENCE IS NOT PROOF: quadratic patterns are not reported, and an attack the builder does not find is not a row.
ponytail: literals and `new RegExp("literal")` only, no data flow; upgrade path: a real JS parser.
"""
import json, os, re, shutil, subprocess, sys, time, warnings

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from header_config import relpath  # noqa: E402
from http_timeout_map import files  # noqa: E402
from route_auth_map import read  # noqa: E402

BUDGET_S = 8
MAX_FILE, MAX_LINE = 300_000, 5_000  # the own text scan stays linear and quick below these
SCAN_S = 30  # and one file with very many patterns cannot take the whole run
ALPHA = "a0 _-.:/@=,;x!\n\t\"'<>(){}[]|\\A1#%&*+?^$~`"
SKIP = re.compile(r"//[^\n]*|/\*(?:.*?\*/|.*)|\"(?:\\.|[^\"\\\n])*\"|'(?:\\.|[^'\\\n])*'", re.S)
LIT = re.compile(r"/((?:\\.|\[(?:\\.|[^\]\\\n])*\]|[^/\\\[\n])+)/([a-z]*)")
NEWRE = re.compile(r"""RegExp\s*\(\s*(["'])((?:\\.|(?!\1)[^\\\n])*)\1\s*(?:,\s*(["'])([a-z]*)\3\s*)?\)""")
BEFORE = re.compile(r"(?:^|[(,=:\[!&|?{};+\-*%~^]|=>|\b(?:return|typeof|case|do|else|in|of|void|delete|throw|new|yield|await))\s*$")
SOURCE = re.compile(r"\b(?:req|request|ctx(?:\.request)?)\??\.(?:body|query|params|headers|cookies|url)\b|\bsearchParams\.get\(")
ARG = r"([\w$]+(?:\??\.[\w$]+|\[[^\]\n]{0,40}\])*)"
TESTED = re.compile(r"\s*\.\s*(?:test|exec)\(\s*%s" % ARG)
TAKES = re.compile(r"%s\??\.(?:match|matchAll|replace|replaceAll|split|search)\(\s*$" % ARG)


def literals(text):
    """(offset, end, source, flags) of every regex literal and `new RegExp("…")`; comments and strings are stepped over."""
    i, n, out = 0, len(text), []
    for m in NEWRE.finditer(text):
        out.append((m.start(), m.end(), re.sub(r"\\(\\)|\\([\"'])", lambda x: x.group(1) or x.group(2), m.group(2)), m.group(4) or ""))
    while i < n:
        if text[i] in "/\"'":
            m = SKIP.match(text, i)
            if m: i = m.end(); continue
            if text[i] == "/" and BEFORE.search(text[max(0, i - 40):i]):
                m = LIT.match(text, i)
                if m: out.append((i, m.end(), m.group(1), m.group(2))); i = m.end(); continue
        i += 1  # ponytail: template literals are scanned as code, so a quote inside one can hide the rest of its line
    return sorted(out)


def parse(src):
    """A small tree of a JS pattern: a list of branches, each a list of (kind, value, unbounded); kind c=characters, g=group, z=zero width."""
    pos = 0
    def alt():
        nonlocal pos
        branches = [[]]
        while pos < len(src):
            ch = src[pos]
            if ch == ")": break
            pos += 1
            if ch == "|": branches.append([]); continue
            if ch == "(":
                head = re.compile(r"\?(?::|=|!|<=|<!|<[\w$]+>|[a-z-]+:)").match(src, pos)
                if head: pos = head.end()
                body = alt(); pos += 1
                node = ("z", None) if head and head.group() in ("?=", "?!", "?<=", "?<!") else ("g", body)
            elif ch == "[":
                m = re.compile(r"\^?(?:\\.|[^\]\\])*\]").match(src, pos)
                if not m: raise ValueError("class")
                node = ("c", chars("[" + m.group())); pos = m.end()
            elif ch == "\\":
                e = src[pos:pos + 1]; pos += 1
                node = ("z", None) if e in ("b", "B", "k") or e.isdigit() else ("c", chars("\\" + e))
            elif ch in "^$": node = ("z", None)
            else: node = ("c", chars(".") if ch == "." else ch)
            q = re.compile(r"(?:[*+?]|\{(\d+)(,(\d*))?\})\??").match(src, pos)
            low, many = 1, False
            if q:
                pos = q.end(); t = q.group()[0]
                low = 0 if t in "*?" else 1 if t == "+" else min(int(q.group(1)), 50)
                many = t in "*+" or (t == "{" and q.group(2) is not None and (not q.group(3) or int(q.group(3)) >= 20))
            branches[-1].append((node[0], node[1], many, low))
        return branches
    return alt()


def chars(cls):
    """A few characters of ALPHA that the one-character pattern accepts."""
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            r = re.compile(cls, re.A)
    except re.error:
        return cls[-1]
    return "".join(c for c in ALPHA if r.fullmatch(c))[:3] or "é"


def samples(branches):
    """Up to 6 short strings the alternatives can match (best effort; `node` decides what is slow)."""
    out = []
    for seq in branches:
        base = [""]
        for kind, val, many, low in seq:
            if kind == "z": continue
            opts = list(val) if kind == "c" else samples(val)
            k = min(max(low, 1 if kind == "g" else low), 50)
            base = [(b + o * k)[:60] for b in base for o in (opts[:3] or [""])][:6]
        out += base
    return list(dict.fromkeys(out))[:6]


def attacks(src):
    """(prefix, pump) pairs: for each unbounded repetition, what leads to it and one string it repeats."""
    out = []
    def walk(branches, lead):
        for seq in branches:
            pre = lead
            for kind, val, many, low in seq:
                if kind == "z": continue
                body = list(val) if kind == "c" else samples(val)
                if many:
                    pumps = body + [body[0] + body[-1]] if body else []
                    out.extend((pre, p) for p in pumps if p)
                if kind == "g": walk(val, pre)
                if low: pre = (pre + (body[0] if body else "") * low)[:60]
    walk(parse(src), "")
    out = list(dict.fromkeys(out))
    return list(dict.fromkeys(out + [("", p) for _, p in out]))[:16]


WORKER = r"""
const vm = require("vm"), fs = require("fs");
const jobs = JSON.parse(fs.readFileSync(0, "utf8")), end = Date.now() + jobs.budget;
// One guarded call runs many strings (a guard per string would cost more than the match itself).
const ctx = vm.createContext({ now: () => Number(process.hrtime.bigint()) / 1e6 });
const run = new vm.Script("for (; at < list.length; at++) { t0 = now(); r.lastIndex = 0; r.test(list[at]); d = now() - t0; times[at] = d; if (d >= 20) break; }");
function batch(list) {
  Object.assign(ctx, { list, times: [], at: 0, t0: 0 });
  while (ctx.at < list.length && Date.now() <= end) {
    try { run.runInContext(ctx, { timeout: 250 }); } catch (e) { ctx.times[ctx.at] = ctx.now() - ctx.t0; }
    if (ctx.times[ctx.at] >= 20) break;
    ctx.at++;
  }
  return ctx.times;
}
const again = (s, t) => Math.min(t, batch([s])[0]);
function measure(job) {
  const short = [], long = [];
  for (const [pre, pump] of job.attacks) for (const tail of ["!", "\n!"]) {
    const make = (len) => pre + pump.repeat(Math.max(1, Math.floor((len - pre.length - tail.length) / pump.length))) + tail;
    for (let len = 8; len <= Math.min(64, job.max); len += 4) { const s = make(len); if (s.length <= job.max) short.push([s, pump]); }
    if (job.max >= 512) long.push([make(256), make(512), pump]);
  }
  let t = batch(short.map((x) => x[0]));
  const hit = t.length - 1;
  if (t[hit] >= 20) {
    const [s, pump] = short[hit], ms = again(s, t[hit]);
    if (ms >= 20) return ["redos-backtracking", s.length, Math.round(ms), pump];
  }
  const first = batch(long.map((x) => x[0]));
  for (const [i, [a, b, pump]] of long.entries()) {
    if (Date.now() > end) return undefined;
    const ta = first[i] === undefined ? batch([a])[0] : first[i];
    if (!(ta >= 1)) continue;
    const t1 = batch([b])[0], tb = again(b, t1), la = again(a, ta);
    if (tb >= 20 && (tb >= 250 || Math.log2(tb / la) >= 2.5)) return ["redos-polynomial", b.length, Math.round(tb), pump];
  }
  return Date.now() > end ? undefined : null;
}
jobs.list.forEach((job, i) => {
  let found;
  try { ctx.r = new RegExp(job.src, job.flags.replace(/g/g, "")); } catch (e) { fs.writeSync(1, JSON.stringify([i, null]) + "\n"); return; }
  found = measure(job);
  if (found !== undefined) fs.writeSync(1, JSON.stringify([i, found]) + "\n");
});
"""


def measure(jobs, budget=BUDGET_S):
    """{index: None or [rule, length, ms, pump]} for the jobs `node` got to; a job that is missing was not measured. Never hangs."""
    node = shutil.which("node")
    if not node: return {}
    env = {k: v for k, v in os.environ.items() if k not in ("NODE_OPTIONS", "NODE_PATH")}
    try:
        out = subprocess.run([node, "-e", WORKER], env=env, input=json.dumps({"budget": budget * 1000, "list": jobs}).encode(),
                             capture_output=True, timeout=budget + 5, cwd="/").stdout
    except subprocess.TimeoutExpired as e:
        out = e.stdout or b""
    return dict(json.loads(line) for line in out.decode().split("\n")[:-1])


def use(text, needle, named, cache):
    """(sender or None, length limit or None) from the places in this file that visibly run `needle`, a literal or the name it was given."""
    if needle in cache: return cache[needle]
    sender, limits, i = None, [], text.find(needle)
    while i >= 0:
        end, here, i = i + len(needle), i, text.find(needle, i + 1)
        if named and (here and (text[here - 1].isalnum() or text[here - 1] in "_$.")): continue
        m, stop = TESTED.match(text, end), end
        if m: stop = m.end()
        else: m = TAKES.search(text, max(0, here - 120), here)
        if not m: continue
        arg, head = m.group(1), text[max(0, m.start() - 5000):m.start()]
        before = "\n".join(head[-600:].split("\n")[-8:]) + text[m.start():stop]
        a = re.escape(arg)
        lim = (re.search(r"%s\.length\s*>=?\s*(\d+)[^\n]*\n?[^\n]*\b(?:return|throw)\b" % a, before)
               or re.search(r"%s\.length\s*<=?\s*(\d+)\s*&&" % a, before)
               or re.search(r"\b%s\s*=[^\n]*\.(?:slice|substring)\(\s*0\s*,\s*(\d+)\s*\)" % a, head))
        limits.append(int(lim.group(1)) if lim else 10 ** 9)
        value = arg + text[m.end(1):m.end(1) + 20] if arg.endswith(("req", "request", "searchParams.get")) else arg
        if not SOURCE.search(value):
            d = None
            for d in re.finditer(r"\b(?:const|let|var)\s+(?:%s\b|\{[^}\n]*\b%s\b[^}\n]*\})\s*=\s*([^\n;]+)" % (a, a), head): pass
            value = d.group(1) if d else ""
        s = SOURCE.search(value)
        if s: sender = re.match(r"[\w$.?]+", value[s.start():]).group()
    cache[needle] = sender, max(limits, default=None)
    return cache[needle]


def scan(root):
    """(rows, files read, patterns, patterns not measured, files left out for size) for the server-side JS/TS files under root."""
    jobs, where, n = {}, [], 0
    fs, huge = files(root)
    big = [""] * huge  # over the shared reader's 1 MB: counted there, not named
    end_by = time.monotonic() + SCAN_S
    for rel in fs:
        text = read(root, rel)
        if text is None: continue
        if len(text) > MAX_FILE or time.monotonic() > end_by or any(len(line) > MAX_LINE for line in text.split("\n")):
            big.append(relpath(os.path.join(root, rel), root)); continue
        n, cache = n + 1, {}
        for start, end, src, flags in literals(text):
            if time.monotonic() > end_by:
                big.append(relpath(os.path.join(root, rel), root)); break
            if len(src) > 1000 or not re.search(r"[*+]|\{\d+,", src): continue
            try: cand = attacks(src)
            except (ValueError, RecursionError, IndexError, OverflowError): continue
            if not cand: continue
            name = re.search(r"\b(?:const|let|var)\s+([\w$]+)\s*=\s*$", text[max(0, start - 200):start])
            found = [use(text, text[start:end], False, cache)] + ([use(text, name.group(1), True, cache)] if name else [])
            sender = next((s for s, _ in reversed(found) if s), None)
            limit = max((lim for _, lim in found if lim is not None), default=10 ** 9)
            key = (src, flags, limit)
            jobs.setdefault(key, {"src": src, "flags": flags, "max": limit, "attacks": cand})
            where.append((key, rel, text.count("\n", 0, start) + 1, sender))
    keys = list(jobs)
    res = {keys[i]: v for i, v in measure([jobs[k] for k in keys]).items()} if keys else {}
    rows = []
    for key, rel, line, sender in where:
        f = res.get(key)
        if not f: continue
        rule, length, ms, pump = f
        what = "%d characters repeating %s take %d ms" % (length, json.dumps(pump)[:30], ms) if length else pump
        who = "the HTTP client sends the text (%s)" % sender if sender else "lead: who sends the text is not seen here"
        rows.append((relpath(os.path.join(root, rel), root), line, rule, "slow regular expression: %s; %s" % (what, who)))
    return rows, n, len(keys), len(keys) - len(res), big


def main(argv):
    if len(argv) != 2 or not os.path.isdir(argv[1]):
        print("usage: redos_map.py DIR", file=sys.stderr); return 2
    rows, n, total, missed, big = scan(argv[1])
    for r in rows: print("%s\t%d\t%s\t%s" % r)
    if missed:
        print("-\t0\tnot-checked\t%d of %d regular expressions were not measured (%s)" % (missed, total, "no node" if not shutil.which("node") else "time limit"))
    if big:
        named = [x for x in big if x]
        print("-\t0\tnot-checked\t%d file(s) not read for size or time (over 300 KB, a line over 5,000 characters, or after %d s%s)" % (len(big), SCAN_S, "; first 3: " + ", ".join(named[:3]) if named else ""))
    print("redos: %d files, %d patterns, %d leads; silence is not proof" % (n, total, len(rows)) if n or big else "redos: no source files", file=sys.stderr)
    return 0


if __name__ == "__main__": sys.exit(main(sys.argv))
