#!/usr/bin/env python3
"""cost_limit_map.py DIR -- heuristic lead-finder for costly or unbounded HTTP endpoints with no rate or quota limit evidence (CWE-770/400). Report-only, stdlib only.

Usage: python3 -I cost_limit_map.py DIR

Read this when you review an API for denial-of-wallet or resource exhaustion: an endpoint that calls an LLM or paid API, takes a file upload, searches, exports, or lets the
client pick the page size costs the owner money or CPU on every call, and an attacker can repeat it without limit. dynamic_probe.py --rate-endpoint sees a missing limit only on a
running app; this is the static side. A row is a lead, never a finding, and SILENCE IS NOT PROOF OF A LIMIT: a gateway, WAF or host may limit where this scan cannot see.

Handlers come from route_auth_map.py (Express/Router/Hono/Fastify, Next route handlers and pages/api, FastAPI, Flask, and its `--all` inventory: Go, Spring, Django, PHP: Symfony `#[Route]`/`@Route`, Laravel `Route::post(...)`). A Go registration, a Django
`path(route, view)` and a Next `export const GET = handler` re-export are followed to the function they name (attempt_limit_map.units). A handler's text runs from its line to the next
handler of the same file. It is costly when, comments ignored, that text (or its route path) shows one of:
- llm: an OpenAI/Anthropic/Gemini/Mistral/Groq/Cohere/Replicate/ElevenLabs/Vercel-AI-SDK call (`chat.completions`, `messages.create`, `generateText`, `streamText`, `api.openai.com`...);
- llm: also a caller-supplied `prompt` field read from the request, an `llm|ai|gpt|claude|model...->chat|complete|generate|ask(` call, or a call to a same-repo function (one hop, by name) whose own text shows an llm call;
- send: email, SMS or bot message (a `/send` endpoint on a mail/sms host, sendgrid, mailgun, postmark, twilio, nodemailer, smtplib, SES, `Mail::send`, `mailer->send`, `send_mail(`, a `send...Email(` or `send...Sms(` call, `sendMessage` on a bot, telegram or slack receiver);
- upload: multer/busboy/formidable, `formData()`, `req.file(s)`, `request.files`, `UploadFile`, `get_data()`, a NestJS `FileInterceptor` with no `fileSize` limit in the call, `MultipartFile`, `FormFile`, or a Go `io.ReadAll|Copy(.., r.Body)`, or an `upload` route token;
- search: a `search` route token; export: an `export` or `report` route token;
- page-size: `limit`, `pageSize`, `page_size`, `per_page` or `perPage` read from the query string in a handler with no `min`/`max`/`clamp`/`le=`/`MAX_` cap anywhere in it.
Evidence is read per handler (attempt_limit_map.scoped): limit code inside the handler, or at module level, covers it (an import, require, `use` line or PHP property or constructor-parameter declaration that only names a limiter library is not evidence; a Go `.Use(limiter)` inside a `Route(`/`Group(` closure covers only the routes registered in that closure, a root-level Use covers the package); code inside another handler, or in a helper function only
another handler calls, does not. A limiter that handlers only attach through a Go `.With(limiter)` chain on their own registration line covers just those routes: its declaration (`limiter := ...`, `func limiter(`) is not module-level cover for the rest, while a `Use(limiter)` or any other use still is. Evidence in a file of another language family (go, php, java/kt, py, js/ts) never covers. Evidence, first hit wins: rate-limit code in the handler's file (rate-limit, ratelimit, limiter, express-rate-limit, @upstash/ratelimit, slowapi, flask-limiter, throttler,
express-slow-down, quota, `429`, too many requests; a bare `throttle` is not evidence), then the same in any scanned file below the package root (nearest ancestor holding
package.json, pyproject.toml, requirements.txt, setup.py, setup.cfg or Pipfile, else DIR).

Rows: TSV on stdout, `file<TAB>line<TAB>rule<TAB>message`, one per costly handler, sorted; plus `unbounded-body` rows (below). missing-cost-limit: no evidence. cost-limit-evidence: evidence found; check it covers the route.
unbounded-body (CWE-770), a handler whose text reads the whole body (`formData()`/`text()`/`arrayBuffer()`/`blob()`, `request.body()`/`get_data()`/`files`, a no-size `.read()` on a request, stream or UploadFile receiver) with no
streamed byte count and no framework limit (bodySizeLimit, bodyLimit, MAX_CONTENT_LENGTH, multer/busboy fileSize...) in its package; the message says "only cap is Content-Length" when the handler checks that header
(a chunked body skips it). Also an express/bodyParser json/urlencoded/raw/text call whose `limit` is infinite or at least 10 MB; a call without `limit` (default 100kb) is not flagged.
Limit code in another file never clears a route silently: handlers with none in their own or registration files keep their cost-limit-evidence row and get ONE missing-cost-limit row
for each package root and language family, built by attempt_limit_map.elsewhere(): the routes and where the limit code is, for you to check. An app-wide limiter in another file gets it too; a Go group's limiter in
the registration file counts as the route's own, wherever its handler is written.
stderr: one summary line, or "cost-limit: no HTTP handler found" when route_auth_map finds none. Exit 0; 2 with usage on a bad argument. Reads files only.

ponytail: evidence is package-scoped (a limiter anywhere in the package, outside other handlers, counts, bar import lines and closure-group Use calls; closure braces are counted naively); a handler delegated to another file (`app.post("/x", ctrl.run)`) is judged on its own lines only; gateway
limits are not seen; whether limit code in another file reaches a route is not decided, the package row only asks; keyword lists are fixed. Upgrade to per-framework parsing if precision matters more.
"""
import os, re, sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from attempt_limit_map import ELSEWHERE, covered, declend, defs, elsewhere, farnote, pkgroot, regskips, shown, spans, throttled, units, walk  # noqa: E402
from route_auth_map import pymask, read  # noqa: E402
from tenant_scope_check import close_of, lineno, mask  # noqa: E402

LLM = re.compile(r"chat\.completions|\.messages\.(?:create|stream)|\.responses\.create|\bgenerate(?:Text|Object)\s*\(|\bstream(?:Text|Object)\s*\(|api\.(?:openai|anthropic|groq|mistral|cohere|elevenlabs)\.|"
                 r"generativelanguage\.googleapis|api\.replicate\.com|"
                 r"(?:\b(?:req|request|body|json|data|payload|form|POST|args|params|query|input|FormValue|getParameter)\b[^\n]*?[.\"'\[(]\s*|@Request\w+[^\n]*\b)prompt\b|\b(?:OpenAI|Anthropic|AsyncOpenAI|AsyncAnthropic|Groq|Cohere|Replicate)\s*\(|ChatCompletion|\bgenerate_content\s*\(|\b(?:llm|ai|gpt|claude|gemini|openai|anthropic|model)\w*\s*(?:->|\.)\s*(?:chat|complete|completion|generate|ask|invoke)\s*\(|\.invoke\(\s*\{?\s*(?:messages|prompt)", re.I)
SEND = re.compile(r"https?://[^\s\"'`]*(?:mail|sms|email)[^\s\"'`/]*/[^\s\"'`]*send|\b(?:sendgrid|mailgun|postmark|twilio|nodemailer)\b|\bapi\.resend\.com|\bsmtplib\b|\bsmtp\.SendMail\s*\(|\b(?:SESClient|SendEmailCommand|SendRawEmail)\b|"
                  r"\b(?:Mail|Mailer)::(?:to|send|raw)\b|\bmailer\s*(?:->|\.)\s*send\s*\(|\bSmtpClient\b|\bsend_mail\s*\(|\bsendMail\s*\(|\b\w*[mM]ail\w*\.send\s*\(|\.createTransport\s*\(|"
                  r"\bsend\w*(?:Email|SMS)\s*\(|\b\w*(?:bot|telegram|slack)\w*\??\.(?:\w+\??\.)?send(?:Chat)?Message\s*\(", re.I)
INTERCEPT = re.compile(r"\b(?:(?:Any)?Files?|FileFields)Interceptor\s*\(")  # NestJS upload; a literal `fileSize` limit in the call clears it
UPLOAD = re.compile(r"\b(?:multer|busboy|formidable|multiparty)\b|\.formData\s*\(|\breq\.files?\b|\brequest\.files\b|\bUploadFile\b|\bupload\.(?:single|array|any|fields)\b|\brequest\.get_data\s*\(|\bMultipartFile\b|\brequest\.FILES\b|\.FormFile\(|\bParseMultipartForm\b|\b(?:io|ioutil)\.(?:ReadAll|Copy)\([^)\n]*\b(?:r|req|request)\.Body\b")
SIZE = re.compile(r"(?:query|searchParams|args|params|Query|(?-i:GET|POST)|FormValue|getParameter)[^\n]*\b(?:limit|pageSize|page_size|per_page|perPage)\b|\b(?:limit|pageSize|page_size|per_page|perPage)\b[^\n]*(?:req\.query|searchParams|request\.args|Query\()|@RequestParam[^\n]*\b(?:(?:int|long|Integer|Long)\s+(?:limit|pageSize|page_size|per_page|perPage)\b|(?:limit|pageSize|page_size|per_page|perPage)\s*:\s*(?:Int|Long)\b)", re.I)
SIZEP = re.compile(r"@RequestParam[^\n]*\b(?:(?:int|long|Integer|Long)\s+size|size\s*:\s*(?:Int|Long))\b")
CAP = re.compile(r"\bmin(?:Of)?\(|coerce(?:In|AtMost)|Math\.min|\bmax\(|Math\.max|clamp|\ble\s*=|\bMAX_|\bmax[A-Z_]\w*", re.I)
SEG = {"search": "search", "export": "export", "exports": "export", "report": "export", "reports": "export", "upload": "upload", "uploads": "upload"}
EVID = re.compile(r"(?i:rate[-_]?limit|(?<!de)limiter|slowapi|throttler|slow[-_]?down|\bquota|\b429\b|too[-_ ]?many[-_ ]?requests)")
GROUP = re.compile(r"\.(?:Route|Group)\s*\([^{}\n]*?func\s*\([^)]*\)\s*\{")  # a Go closure group (chi Route/Group, gin or echo Group): the match ends at the closure's `{`
USE = re.compile(r"\.Use\(((?:[^()]|\([^()]*\))*)\)")
IMPORT = re.compile(r"^[ \t]*import\b[^;'\"`()]*?\bfrom\s*['\"][^'\"\n]*['\"]|^[ \t]*import\s*['\"][^'\"\n]*['\"]|^[ \t]*(?:const|let|var)\s+[\w${}, \t]+=\s*require\(\s*['\"][^'\"\n]*['\"]\s*\)[ \t]*;?[ \t]*$"
                    r"|^[ \t]*import\s+[\w., \t]+$|^[ \t]*from\s+[\w.]+\s+import\b(?:[^\n(]*\([^)]*\)|[^\n]*)|\b(?:private|protected|public)\s+(?:(?:readonly|static)\s+)*(?:[\w\\?|]+\s+)?\$\w+|^use\s+(?:function\s+|const\s+)?[\w\\]+[^;\n]*;", re.M)  # JS/TS, Python and PHP import lines
WITH = re.compile(r"\.With\(((?:[^()]|\([^()]*\))*)\)")
UB = "unbounded-body"
MISSING = "%s endpoint with no rate-limit or quota code found in this file or its package (a gateway or host may still limit; confirm with dynamic_probe.py --rate-endpoint (add --data JSON for a POST endpoint))"
WHOLE = re.compile(r"\b(?:req|request|c\.req|ctx\.req)\.(?:formData|text|arrayBuffer|blob)\s*\(\s*\)|\brequest\.(?:body|get_data)\s*\(|\brequest\.files\b")
READ = re.compile(r"\b(?:request|req|stream)\.(?:body\.|stream\(\)\.)?read\(\s*\)")  # plus `await <name>.read()` for a parameter annotated UploadFile; never an fs or open() handle
UPF = re.compile(r"\b(\w+)\s*:\s*UploadFile\b")
STREAM = re.compile(r"(?:getReader\(|for await|iter_bytes|\.on\(\s*[\"']data)[\s\S]*\+=|\+=[\s\S]*(?:getReader\(|for await|iter_bytes)|\.read\(\s*\d")  # a byte count grown while the body streams
CLEN = re.compile(r"content[-_]length", re.I)
FWLIM = re.compile(r"bodySizeLimit|\bbodyLimit\b|body_limit|MAX_CONTENT_LENGTH|MAX_FORM_MEMORY_SIZE|maxFileSize|max_upload_size|sizeLimit|limits\s*:\s*\{[^}]*fileSize")
PARSER = re.compile(r"\b(?:express|bodyParser|body_parser)\.(?:json|urlencoded|raw|text)\(")
LIMIT = re.compile(r"\blimit\s*:\s*([^,}\n]+)")
UNITS = {"kb": 1 << 10, "mb": 1 << 20, "gb": 1 << 30}
BIG = 10 << 20  # a body-parser limit at or above 10 MB (or infinite) is flagged; the 100kb default is not
FOUND = "%s endpoint: limit code found (%s at %s:%d); check it covers this route"


def cmp_cap(text, z):
    """True when the variable the page-size line z (a SIZE match in text) assigns, or the size name itself, is compared with a number above 1 in either direction (`n > 100`, `n <= 100`, `100 < n`); a floor against 0 or 1 (`n < 1`, `n > 0`, `n >= 1`) is no cap."""
    line = text[text.rfind("\n", 0, z.start()) + 1:text.find("\n", z.end())]
    line = re.sub(r"\w+\s*=\s*\"[^\"]*\"", "", line)  # drop annotation args such as `defaultValue = "10"` so the name after them survives the split
    names = "|".join(set(re.findall(r"\w+", line.split("=")[0])) | {"limit", "pageSize", "page_size", "per_page", "perPage"})
    pat = r"\b(?:{0})\b\s*[<>]=?\s*(\d+)|(\d+)\s*[<>]=?\s*\b(?:{0})\b".format(names)
    return any(int(a or b) > 1 for a, b in re.findall(pat, text))


def lang(f):
    """Language family of file f (go, php, java, py, else js): evidence in another family is no cover."""
    return {"go": "go", "php": "php", "java": "java", "kt": "java", "py": "py"}.get(f.rpartition(".")[2], "js")


def detach(texts, sks):
    """Blank, in texts (same length), the declarations of every limiter name that handlers only attach through a Go `.With(name)` chain on their registration line: such a name is
    cover for the routes that attach it, not for the rest of the package (the registration line itself is kept, and so is a `Use(name)` or any other use)."""
    use = {}  # name -> {(file, offset)} of its occurrences inside a registration line's `.With(...)`
    for f, t in texts.items():
        for a, b in sks[f]:
            for w in WITH.finditer(t, a, b):
                for n in re.finditer(r"[A-Za-z_]\w*", w[1]):
                    if EVID.search(n[0]): use.setdefault(n[0], set()).add((f, w.start(1) + n.start()))
    for n, at in use.items():
        occ = [(f, m.start()) for f, t in texts.items() for m in re.finditer(r"\b%s\b" % re.escape(n), t)]
        decl = re.compile(r"^\s*(?:func|def|function|const|let|var|type|public|private|protected)\b|\b%s\s*:?=(?!=)" % re.escape(n))
        rest = [o for o in occ if o not in at]
        if rest and all(decl.search(texts[f].split("\n")[texts[f].count("\n", 0, i)]) for f, i in rest):
            for f, i in rest: texts[f] = texts[f][:i] + " " * len(n) + texts[f][i + len(n):]


def noimp(t):
    """Blank, in masked text t (same length), every import, require or `use` line that names a limiter: it names the library, it does not apply it."""
    return IMPORT.sub(lambda m: re.sub(r"[^\n]", " ", m[0]) if EVID.search(m[0]) else m[0], t)


def block(t, i):
    """End offset of the brace block whose `{` is t[i] (braces inside strings are counted: a ponytail shortcut)."""
    d = 0
    for j in range(i, len(t)):
        d += (t[j] == "{") - (t[j] == "}")
        if d == 0: return j + 1
    return len(t)


def groups(texts, us, sks):
    """Bind a Go `.Use(limiter)` made inside a `Route(`/`Group(` closure to the routes registered inside that closure's braces (innermost closure wins), or `X.Use(...)` on a `X := r.Group(...)` variable to the routes registered on X or its sub-groups. The Use call, and the limiter's
    `func name(` body (or `name := fn(...)` alias target) when the group is its only user, become skip spans (no cover for the rest of the package); the evidence lines join the registration lines of the closure's handlers.
    A root-level Use is in no group and stays package cover."""
    go = {f: t for f, t in texts.items() if f.endswith(".go")}
    ln = lambda t, i: t.count("\n", 0, i) + 1
    cs = {f: [(g.end() - 1, block(t, g.end() - 1)) for g in GROUP.finditer(t)] for f, t in go.items()}
    def grp(f, m):
        """Handlers of file f registered on the router variable `X` of `X.Use(...)` (match m) when X := <router>.Group(...), or on a sub-group of X; else None. A local X is looked up only in the top-level func that declares it."""
        t = go[f]
        x = re.search(r"(\w+)\s*$", t[:m.start()])
        a, b = 0, len(t)
        if x:  # `X :=` or `var X =` in the top-level func of the Use: that func's variable only, not a same-named one elsewhere in the file
            at = [0, *(d.start() for d in re.finditer(r"^func\b", t, re.M)), len(t)]
            lo, hi = max(i for i in at if i <= m.start()), min(i for i in at if i > m.start())
            if re.search(r"(?:\b{0}\s*:=|^[ \t]+var\s+{0}\s*=)\s*\w+\s*\.\s*Group\s*\(".format(re.escape(x[1])), t[lo:hi], re.M): a, b = lo, hi
        fam = {x[1]} if x and re.search(r"\b%s\s*:?=\s*\w+\s*\.\s*Group\s*\(" % re.escape(x[1]), t[a:b]) else set()
        while fam and (more := {y[1] for y in re.finditer(r"\b(\w+)\s*:?=\s*(\w+)\s*\.\s*Group\s*\(", t[a:b]) if y[2] in fam} - fam): fam |= more
        recv = lambda n: (re.match(r"\s*(\w+)\s*\.", go[f].split("\n")[n - 1]) or [0, None])[1]  # the router variable a registration line starts with
        if fam:
            return [u for u in us.get(f, []) if any(r == f and ln(t, a) <= n <= ln(t, b) and recv(n) in fam for r, n in u[4])]
    ids = lambda m, g: [(m.start(g) + n.start(), n[0]) for n in re.finditer(r"[A-Za-z_]\w*", m[g])]
    close = lambda f, a, b: [u for u in us.get(f, []) if any(r == f and ln(go[f], a) <= x <= ln(go[f], b) for r, x in u[4])]  # handlers registered inside a closure
    calls = []  # (file, Use match, handlers it covers): inside a closure group, or on a Group variable
    for f, t in go.items():
        for m in USE.finditer(t):
            c = [x for x in cs[f] if x[0] < m.start() < x[1]]
            hs = close(f, *min(c, key=lambda x: x[1] - x[0])) if c else grp(f, m)
            if hs is not None: calls.append((f, m, hs))
    scope = {}  # (file, offset) of a scoped use of a name -> (handlers it covers, span to hide from package cover or None)
    for f, m, hs in calls:
        for o, _ in ids(m, 1): scope[(f, o)] = (hs, (f, m.start(), m.end()))
    for f, t in go.items():  # a `.With(...)` chain on a registration line covers just the handlers of that line
        for a, b in sks[f]:
            for w in WITH.finditer(t, a, b):
                for o, _ in ids(w, 1): scope[(f, o)] = ([u for u in us.get(f, []) if (f, ln(t, w.start())) in u[4]], None)
    for f, m, hs in calls:  # limit code written in the Use call itself
        if EVID.search(m[1]):
            for u in hs: u[4].add((f, ln(go[f], m.start())))
            sks[f].append((m.start(), m.end()))
    for g, t in go.items():
        for d in re.finditer(r"^func\s+(\w+)\s*\(", t, re.M):  # a limiter func: its body shows limit code
            o = t.find("{", d.end())
            e = block(t, o) if o >= 0 else 0
            h = EVID.search(t, d.start(), e)
            if not h: continue
            own = {d[1]: {(g, d.start(1))}}  # name -> offsets that declare it, not use it: the func, and each alias `n := fn(...)`, `var n = fn(...)`
            for f, ft in go.items():
                if d[1] not in ft or not re.search(r"=\s*%s\s*\(" % re.escape(d[1]), ft): continue  # cheap tests before the `^` pattern: most files never alias this func
                for x in re.finditer(r"^[ \t]*(?:var\s+)?(\w+)\s*:?=\s*(%s)\s*\(" % re.escape(d[1]), ft, re.M): own[x[1]] = {(f, x.start(1))}; own[d[1]].add((f, x.start(2)))
            occ = [(f, i.start(), n) for n in own for f, ft in go.items() if n in ft for i in re.finditer(r"%s\b(?<!\w%s)" % (re.escape(n), re.escape(n)), ft) if (f, i.start()) not in own[n]]  # the whole word, the name first: a leading `\b` pattern is tried at every character
            if not any((f, i) in scope for f, i, _ in occ) or any((f, i) not in scope for f, i, _ in occ): continue  # an unscoped use keeps it package cover
            cov = (g, ln(t, h.start()))
            for f, i, _ in occ:
                hs, sp = scope[(f, i)]
                for u in hs: u[4].add(cov)
                if sp: sks[f].append(sp[1:])
            sks[g].append((d.start(), e))  # every use is scoped: the body is no cover for the rest of the package


def kinds(text, route):
    """Sorted cost kinds (llm, send, upload, search, export, page-size) shown by a handler's masked text and route path."""
    k = {SEG[s] for s in re.split(r"[^a-z0-9]+", route.lower()) if s in SEG}
    if LLM.search(text): k.add("llm")
    if SEND.search(text): k.add("send")
    if UPLOAD.search(text): k.add("upload")
    for x in INTERCEPT.finditer(text):
        e = close_of(text, x.end() - 1)
        if "fileSize" not in text[x.end():e if e > 0 else None]: k.add("upload")
    z = SIZE.search(text) or (len(re.findall(r"(?<![\w.\"'])size\b(?![\"'])", text)) > 1 and SIZEP.search(text))  # a bare `size` parameter counts only when the body uses it (not a quoted "size" or a `.size` property)
    if z and not CAP.search(text) and not cmp_cap(text, z): k.add("page-size")  # any cap in the handler (a multi-line `Query(..., le=200)` too) clears it
    return sorted(k)


def huge(v):
    """True when a body-parser `limit` value text is infinite or at least BIG bytes: '50mb', 1e8, Infinity, 50 * 1024 * 1024. Unreadable values are not flagged."""
    v = v.strip().strip("\"'`").lower()
    if "infinity" in v or "max_safe" in v: return True
    m = re.fullmatch(r"(\d+(?:\.\d+)?)\s*(kb|mb|gb)?", v)
    if m: return float(m.group(1)) * UNITS.get(m.group(2), 1) >= BIG
    n = [float(x) for x in re.findall(r"\d+(?:\.\d+)?", v)]
    return len(n) > 1 and re.fullmatch(r"[\d.\s*]+", v) is not None and eval_prod(n) >= BIG


def eval_prod(n):
    """Product of the numbers n."""
    p = 1.0
    for x in n: p *= x
    return p


def analyze(root):
    """(rows, handlers, costly): sorted (file, line, rule, message) rows for DIR root, the handler count and the count of costly handlers."""
    files, pkgs = walk(root)
    rows, texts = [], {}
    us = units(root, texts)
    us = {f: v for f, v in us.items() if f in files or f.endswith((".go", ".java", ".kt", ".php"))}
    for rel in files:
        raw = read(root, rel) if rel not in texts else None
        if raw is not None: texts[rel] = (pymask if rel.endswith(".py") else mask)(raw, True)
    texts = {f: t for f, t in texts.items() if t is not None}
    sps = {f: spans(t, us.get(f, [])) for f, t in texts.items()}
    evp = {}  # package root -> first (file, token, line) of limit code that can cover any handler of it
    texts = {f: noimp(t) for f, t in texts.items()}
    sks = regskips(texts, us)
    ext = {id(u): (*u[:4], set(u[4])) for v in us.values() for u in v}  # copies for the package row: there a Go group also covers the handlers of other files; the other rows stay as they were
    groups(texts, dict.fromkeys(texts, [*ext.values()]), {f: [*s] for f, s in sks.items()})
    groups(texts, us, sks)
    detach(texts, sks)
    def evid(rel, u, own, pk):
        """(file, token, line) of limit code for handler u of rel with span own: its own span, module level or registration line, else any file below package root pk."""
        k = (pk, rel, u[0])
        if k not in evp:
            evp[k] = covered(EVID, rel, u, None, texts, sps, sks, [f for f in sorted(texts) if (not pk or f.startswith(pk + "/")) and lang(f) == lang(rel)])
        return covered(EVID, rel, u, own, texts, sps, sks) or evp[k]
    llmfn = {n for t in texts.values() for (a, n), (b, _) in zip(defs(t), [*defs(t)[1:], (len(t), "")]) if LLM.search(t[a:b])}  # names of same-repo functions whose own text calls an LLM
    costly, far = 0, {}  # far: (package root, language family) -> handlers that rest only on limit code in another file
    lim = {}  # package root -> True when a framework body limit is named in a scanned file of it
    for rel in texts:
        pk = pkgroot(rel, pkgs)
        lim[pk] = lim.get(pk, False) or bool(FWLIM.search(texts[rel]))
    for rel in sorted(texts):  # body-parser calls with a huge limit
        for x in PARSER.finditer(texts[rel]):
            y = LIMIT.search(texts[rel][x.end():x.end() + 200].split(")")[0])
            if y and huge(y.group(1)): rows.append((shown(root, rel), lineno(texts[rel], x.start()), UB, "body parser limit: %s allows a huge body (CWE-770); the default is 100kb" % y.group(1).strip()))
    for rel, rs in us.items():
        lines = texts[rel].split("\n")
        pk = pkgroot(rel, pkgs)
        for u, own in zip(rs, sps[rel]):
            ln, end, route = u[0], u[1], u[3]
            body = "\n".join(lines[ln - 1:max(end, ln)])
            whole = WHOLE.search(body) or READ.search(body) or any(re.search(r"\b%s\.read\(\s*\)" % n, body) for n in UPF.findall(body))
            if whole and not STREAM.search(body) and not any(v for k, v in lim.items() if not pk or k == pk or k.startswith(pk + "/")):  # own package and below; a root or sibling limit does not cover it
                rows.append((shown(root, rel), ln, UB, "only cap is Content-Length: a chunked body skips the header check (CWE-770)" if CLEN.search(body) else "whole request body read: no streamed byte count or framework body limit found (CWE-770)"))
            ks = kinds(body, route)
            if "llm" not in ks and any(re.search(r"(?<![\w$])(?:(?:->|\.|::)\s*)?%s\s*\(" % re.escape(n), body) for n in llmfn): ks = sorted(ks + ["llm"])  # one hop: a same-repo helper that calls an LLM
            if not ks: continue
            costly += 1
            what = "/".join(ks)
            h = evid(rel, u, own, pk)
            out, ownf = shown(root, rel), {rel} | {f for f, _ in u[4]}
            if h and not covered(EVID, rel, ext[id(u)], own, texts, sps, sks, sorted(ownf)) and not throttled(rel, u, own, texts): far.setdefault((pk, lang(rel)), []).append((rel, ln, "%s %s (%s:%d)" % (u[2], route, out, ln), ownf))
            rows.append((out, ln, "cost-limit-evidence", FOUND % (what, h[1], shown(root, h[0]), h[2])) if h else (out, ln, "missing-cost-limit", MISSING % what))
    for (pk, fam), lst in far.items():
        rows.append(elsewhere(root, "missing-cost-limit", "costly route", lst, EVID, texts, [f for f in sorted(texts) if (not pk or f.startswith(pk + "/")) and lang(f) == fam]))
    return sorted(rows), sum(map(len, us.values())), costly


def main(argv):
    """Print the rows for the directory argv[1] and the summary line on stderr; return 0, or 2 on a usage error."""
    if len(argv) != 2 or not os.path.isdir(argv[1]):
        print("usage: cost_limit_map.py DIR", file=sys.stderr)
        return 2
    rows, n, c = analyze(argv[1])
    for r in rows: print("%s\t%d\t%s\t%s" % r)
    print("cost-limit: %d handlers, %d costly, %d without limit evidence; silence is not proof of a limit%s" % (n, c, sum(r[2] == "missing-cost-limit" and ELSEWHERE not in r[3] for r in rows), farnote(rows)) if n
          else "cost-limit: no HTTP handler found", file=sys.stderr)
    return 0


if __name__ == "__main__": sys.exit(main(sys.argv))
