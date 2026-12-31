#!/usr/bin/env python3
"""http_timeout_map.py DIR -- deterministic lead-finder for server-side outbound HTTP calls with no deadline (CWE-400, OWASP API4:2023). Report-only, stdlib only.

Usage: python3 -I http_timeout_map.py DIR

Read this when you review a JS/TS service that calls other APIs: a stalled upstream holds the request, its connection and its memory until a runtime or platform limit ends it.
Rows are `file<TAB>line<TAB>rule<TAB>message`; stderr gets one summary line. One rule, `http-no-timeout`:
- `fetch(` whose arguments name no `signal`;
- `axios(...)`, `axios.get/post/put/patch/delete/head/request/create(` or `got(...)` whose arguments name no `timeout` (or `signal`).
It covers every server file, not only route handlers (the bundled `perun.js.fetch-no-timeout` semgrep rule reads handler bodies only). A row is a lead, never a finding: a
wrapper, a default set on a shared client, a gateway or a platform limit can make it harmless. SILENCE IS NOT PROOF of a deadline.

Skipped by design: test, spec, fixture and mock paths, node_modules and similar; files with "use client", browser-only APIs (document.cookie, localStorage, window.location, React
state hooks), with an `@nextcloud/...` import (unless the path says server code or the file imports node:, express, fastify, koa, fs, http, https,
net or child_process), or under components, hooks, public, client, frontend, ui, scripts, evals, mockups or deploy; a browser-relative URL (`fetch("/api/x")`); a pass-through of exactly two bare
identifiers (`fetch(u, i)`, `axios.get(u, c)`; `fetch(url)` is flagged); a spread argument (`...opts`); a file that declares or imports its own `fetch` name; a no-argument `fetch()`; a method declared as `fetch(...): T`; React/SWR hook files; a
`fetch` inside a string (served client script); a `fetch` whose own options say credentials "include" or "same-origin" (a browser
option, so a server call that sets it is not listed, unless its path says server code: `server/`, `pages/api/`, `app/**/route.[jt]s(x)`, `*.server.*`). Comments are blanked.
ponytail: line-and-window text scan, not data flow; a timeout set on the instance (`axios.create({timeout})`) is seen at the create call only, and a Python or Go client is not read.
"""
import os, re, stat, sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from header_config import MAX_BYTES, PRUNE, relpath  # noqa: E402
from route_auth_map import TEST, read  # noqa: E402
from tenant_scope_check import mask  # noqa: E402

JS = (".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx", ".mts", ".cts")
CLIENT = re.compile(r"^\s*[\"']use client[\"']", re.M)
HOOK = re.compile(r"\buse(?:State|Effect|Ref|Query|SWR)\b")  # a client signal only with a react/swr/tanstack import
HOOKIMP = re.compile(r"""\bfrom\s*["'](?:react|swr|@tanstack/[\w-]+)["']""")
BROWSER = re.compile(r"\bdocument\.(?:cookie|get|query|add|title)|\bwindow\.(?:location|addEventListener|parent|open)|\blocalStorage\b|\bsessionStorage\b")
NONSERVER = re.compile(r"(?:^|/)(?:components|hooks|public|client|frontend|ui|scripts?|evals?|mockups?|deploy)/")
FETCH = re.compile(r"(?<![\w.$])(?:(?:globalThis|global)\s*\.\s*)?fetch\s*\(")
AXIOS = re.compile(r"(?<![\w.$])axios(?:\.(?:get|post|put|patch|delete|head|request|create))?\s*\(|(?<![\w.$])got(?:\.(?:get|post|put|patch|delete|head))?\s*\(")
SHADOW = re.compile(r"\b(?:const|let|var|function)\s+fetch\b|(?<![\w.$])fetch\s*=(?![=>])|\bimport\s+(?:[\w$]+\s*,\s*)?(?:fetch\b|\{[^}]*(?<![\w$])fetch\b(?!\s+as\b)[^}]*\})")
PASS = re.compile(r"\s*[\w$]+\s*,\s*[\w$]+\s*$")  # (a, b): a wrapper the caller bounds
DECL = re.compile(r"[ \t]*(?:(?:public|private|protected|static|async|abstract|readonly|declare)\s+)*$")  # line start, so `fetch(...): T` is a declaration, not a ternary
BOUND = r"\.\.\.\w"  # a spread may carry the deadline
CRED = re.compile(r"""\bcredentials\s*:\s*(["'`])(?:include|same-origin)\1""")  # a browser option: this call runs in the user's browser
SERVER = re.compile(r"(?:^|/)(?:server|pages/api)/|(?:^|/)app/(?:[^/]+/)*route\.[jt]sx?$|\.server\.[^/]*$")  # server code by its path: the option does not move it to a browser


NEXTCLOUD = re.compile(r"""\bfrom\s*["']@nextcloud/""")  # a Nextcloud app's client side
NODE = re.compile(r"""\b(?:from\s*|require\(\s*)["'](?:node:|(?:express|fastify|koa|fs|fs/promises|http|https|net|child_process)["'])""")


def args(text, i):
    """Text of the call whose `(` is the char before i, up to its matching `)` (balanced, at most 1500 chars); None when no closing paren is found in that window."""
    d, j = 1, i
    while j < len(text) and j - i < 1500:
        d += (text[j] == "(") - (text[j] == ")")
        if d == 0: return text[i:j]
        j += 1
    return None


def own_key(before):
    """True when the text of a call's arguments up to a key leaves it directly in an object that is itself an argument, not nested deeper (a body)."""
    stack = []
    for ch in before:
        if ch in "({[": stack.append(ch)
        elif ch in ")}]" and stack: stack.pop()
    return stack == ["{"]


def files(root):
    out, skipped = [], 0
    for dp, dn, fn in os.walk(root):
        dn[:] = [d for d in dn if d not in PRUNE]
        d = os.path.relpath(dp, root).replace(os.sep, "/")
        for f in fn:
            rel = f if d == "." else d + "/" + f
            if not f.endswith(JS) or f.endswith(".d.ts") or TEST.search(rel) or NONSERVER.search(rel): continue
            try: st = os.lstat(os.path.join(dp, f))
            except OSError: skipped += 1; continue
            if not stat.S_ISREG(st.st_mode): continue
            if st.st_size <= MAX_BYTES: out.append(rel)
            else: skipped += 1
    return sorted(out), skipped


def scan_file(rel, text):
    t, c = mask(text, keep=True), mask(text)  # c: string contents blanked, so a fetch( inside a served client script is not a call
    if not SERVER.search(rel) and NEXTCLOUD.search(t) and not NODE.search(t): return []
    if CLIENT.search(t) or BROWSER.search(c) or (HOOK.search(c) and HOOKIMP.search(t)): return []
    rows = []
    def add(pos, msg):
        r = (rel, text.count("\n", 0, pos) + 1, "http-no-timeout", msg)
        if r not in rows: rows.append(r)
    for m in FETCH.finditer(c):
        a = args(c, m.end())
        if a is None or not a.strip(): continue  # fetch() takes a URL: a bare local named fetch, not the global
        after = c[m.end() + len(a):m.end() + len(a) + 4]
        ls = c.rfind("\n", 0, m.start()) + 1
        if (SHADOW.search(c) or (re.match(r"\s*\)\s*:", after) and DECL.match(c, ls, m.start())) or re.match(r"""["'`]/(?!/)""", t[m.end():m.end() + 2].lstrip())
                or PASS.match(a) or re.search(r"(?:async|function|get|set)\s+$", c[max(0, m.start() - 9):m.start()])): continue
        if not SERVER.search(rel) and any(c.startswith("credentials", k.start()) and own_key(c[m.end():k.start()]) for k in CRED.finditer(t, m.end(), m.end() + len(a))): continue
        if not re.search(r"\bsignal\b|AbortSignal|" + BOUND, a): add(m.start(), "fetch has no signal: a stalled upstream holds the worker")
    for m in AXIOS.finditer(c):
        a = args(c, m.end())
        if a is None or PASS.match(a): continue
        if not re.search(r"\btimeout\b|\bsignal\b|" + BOUND, a) and a.strip() and not re.search(r"\.(?:interceptors|defaults)", c[m.start():m.start() + 40]):
            add(m.start(), "axios/got call has no timeout option: a stalled upstream holds the worker")
    return rows


def main(argv):
    if len(argv) != 2 or not os.path.isdir(argv[1]):
        print("usage: http_timeout_map.py DIR", file=sys.stderr); return 2
    root, rows, n = argv[1], [], 0
    fs, skipped = files(root)
    for rel in fs:
        t = read(root, rel)
        if t is None: skipped += 1; continue
        n += 1
        rows += [(relpath(os.path.join(root, a), root), b, c, d) for a, b, c, d in scan_file(rel, t)]
    for r in rows: print("%s\t%d\t%s\t%s" % r)
    print("http-timeout: %d files, %d leads; silence is not proof of a deadline%s" % (n, len(rows), "; %d files skipped (size, lstat or read error)" % skipped if skipped else "") if n or skipped else "http-timeout: no source files", file=sys.stderr)
    return 0


if __name__ == "__main__": sys.exit(main(sys.argv))
