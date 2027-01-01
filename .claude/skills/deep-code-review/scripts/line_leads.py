#!/usr/bin/env python3
"""line_leads.py - small one-line checks over changed files. Leads to verify, never findings.

Input: paths on stdin, one per line, relative to the cwd.
Output: one TSV row on stdout, flushed per row: `file<TAB>line<TAB>rule<TAB>message`; nothing when there is nothing.

`stripped-identity`: a line that removes everything but letters and digits from a user, account, owner or tenant name
and assigns, compares or indexes with the result on that same line.
`token-in-web-storage`: a line that may write a session or access token to localStorage or sessionStorage.
Both of these leave comments out; the first also leaves out a write of null or '' and names that only hold the word.
`plain-http-send`: a call with a body or credentials to a plain http:// address that is not this machine.
The last two leave test paths out.
`dead-host` (only with `--hosts`): a web address in a changed readme, code or settings file whose host name the name
service says does not exist (no address found). Sends each public-looking host name to the
resolver of this machine and nothing else; no page is requested. One row per host, at its first place, at most 200 hosts.
A resolver that does not answer gives one `not-checked` row, never a "does not exist".
`absent-passes` (test files only): a test says one text comes before another by comparing two positions
(`indexOf(a) < indexOf(b)`, Python `.find`) and never checks in the same test that `a` was found: a missing `a` is
position -1 and the test passes. Positions kept in variables and statements split over lines are not read.
`keyed-redirect` (JavaScript, TypeScript, Python; test paths left out): a key in a custom header (`x-api-key`,
`x-...-token`) on a `fetch`, `axios`, `requests` or `urlopen` call within a few lines, with no redirect setting there:
a redirect to another host keeps the header. A call to an https address written in the same file is left out.
`mailto-unencoded` (test paths left out): a value is put into a `mailto:` link without `encodeURIComponent` or
`encodeURI`, so a `?` or `&` in it adds a subject, a copy or a body. Constants, support addresses, sample data and
the `(mailto:...)` contact in a user-agent are left out.
`in-allow-list` (JavaScript and TypeScript; test paths left out): `value in CONSTANT` used as a condition. On an
object literal it is also true for `toString` and `constructor`. Loops, `.filter`/`.sort` callbacks, `continue`
guards and lines with `hasOwn` are left out.
Otherwise test and fixture paths are read like any other; third_party/, Pods/, bower_components/, *.min.js, files over 2 MB and
lines over 2000 characters are skipped.
"""
import re
import socket
import sys

CODE = (".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".vue", ".svelte", ".astro", ".html", ".py", ".php", ".rb", ".sh")
SKIPPED = re.compile(r"(^|/)(third_party|Pods|bower_components)/|\.min\.js$")

# A removal (or a swap for - or _) of everything outside letters and digits: two different names can end up equal.
STRIP = re.compile(
    r"""\.replace(?:All)?\(\s*/(?:\[\^[^\]]*(?:a-z|A-Z|\\w)[^\]]*\]|\\W)\+?/[a-z]*\s*,\s*(["'])[-_]?\1"""
    r"""|\b(?:re\.sub|preg_replace)\(\s*r?["']/?(?:\[\^[^\]]*(?:a-z|A-Z|\\w)[^\]]*\]|\\W)\+?/?[a-z]*["']\s*,\s*(["'])[-_]?\2"""
    r"""|\.gsub\(\s*/(?:\[\^[^\]]*(?:a-z|A-Z|\\w)[^\]]*\]|\\W)\+?/\s*,\s*(["'])[-_]?\3"""
)
WHO = re.compile(r"(?i)user|login|e_?mail|account|owner|tenant|member|customer|org(?![a-z])|organi[sz]ation|(?:first|last|full|nick|display)_?name")
IDENTITY = re.compile(
    r"""(?i)\b\w*(?:key|id|slug|handle|user|username|owner|tenant|login|account)\b\s*(?::\s*\w+\s*)?=(?!=)|[=!]==?|\[[^\]]*(?:replace|re\.sub|gsub)"""
)
LABEL = re.compile(r"(?i)file_?name|class_?name|test_?id|html_?for|anchor|css|download|branch")


def stripped_identity(path, line, text):
    """Return the message when a person's or tenant's name is cut to plain characters and used as an identity."""
    found = STRIP.search(line)
    if not found or LABEL.search(line) or not WHO.search(line) or not IDENTITY.search(line):
        return None
    return "a name cut down to plain characters is used as an identity: two different names can become one"


TESTFILE = re.compile(r"(^|/)(tests?|__tests__|e2e|specs?)/|\.(test|spec)\.|(^|/)test_[^/]*$|_test\.py$")
TESTSTART = re.compile(r"""^\s*(?:(?:async\s+)?def\s|(?:test|it)(?:\.\w+)?\s*\()""")
_POS = r"""\.(?:indexOf|find)\(\s*("(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*'|`[^`]*`|[\w.]+)\s*\)"""
# Each pattern captures the two needles; the flag says whether the first one is the earlier side.
ORDER = (
    (re.compile(_POS + r"\s*<=?\s*[\w.\[\]]*?" + _POS), True),
    (re.compile(_POS + r"\s*>=?\s*[\w.\[\]]*?" + _POS), False),
    (re.compile(_POS + r"[^;]{0,200}?(?:toBeLessThan(?:OrEqual)?\(|assertLess(?:Equal)?\()[^;]{0,200}?" + _POS), True),
    (re.compile(_POS + r"[^;]{0,200}?toBeGreaterThan(?:OrEqual)?\([^;]{0,200}?" + _POS), False),
    (re.compile(r"assertLess(?:Equal)?\([^;]{0,200}?" + _POS + r"\s*,[^;]{0,200}?" + _POS), True),
    (re.compile(r"assertGreater(?:Equal)?\([^;]{0,200}?" + _POS + r"\s*,[^;]{0,200}?" + _POS), False),
)


def _ordered(line):
    """Yield (earlier needle, later needle) for each comparison of two text positions on the line."""
    if ".find(" not in line and ".indexOf(" not in line:
        return
    for pattern, first_is_earlier in ORDER:
        for match in pattern.finditer(line):
            yield match.groups() if first_is_earlier else match.groups()[::-1]


def _found(needle, block, later, matched):
    """True when a line of the test proves that `needle` is in the text, or puts it after another one.

    `later` (every needle that some line puts second) and `matched` (the lines with a regular expression that must match, backslashes removed) are built once per block.
    """
    if needle in later:
        return True
    # A regular expression that must match is a proof too: `assert.match(text, /name\(x/)`.
    if needle[0] in "\"'`" and any(needle[1:-1].replace("\\", "") in line for line in matched):
        return True
    lines = [line for line in block if needle in line]  # every proof below holds the needle itself, so the other lines are not searched
    if not lines:
        return False
    n = re.escape(needle)
    proof = re.compile(
        rf"""(?<!\.not\.)(?:toContain|toMatch|includes|assertIn)\(\s*{n}|{n}\s+in\s|(?:indexOf|find)\(\s*{n}\s*\)\s*\)?\s*"""
        rf"""(?:>=\s*0|>\s*-1|!==?\s*-1|\.toBeGreaterThan(?:OrEqual)?\(\s*-?[01]\b|\.not\.toBe\(\s*-1|,\s*-1\s*\))"""
        rf"""|(?:-1\s*<|0\s*<=)\s*[\w.]*(?:indexOf|find)\(\s*{n}"""
    )
    return any(proof.search(line) for line in lines)


def absent_passes(path, text):
    """Yield (line number, message) where an order assertion also passes when the earlier text is missing."""
    if not TESTFILE.search(path):
        return
    lines = text.split("\n")
    starts = [0] + [i for i, line in enumerate(lines) if TESTSTART.match(line)] + [len(lines)]
    for begin, end in zip(starts, starts[1:]):
        block = [line for line in lines[begin:end] if len(line) <= 2000]
        pairs = [(number, list(_ordered(line))) for number, line in enumerate(lines[begin:end], begin + 1) if len(line) <= 2000]
        later = {second for _, found in pairs for _, second in found}
        matched = [line.replace("\\", "") for line in block
                   if ("assert.match(" in line or ".toMatch(" in line) and ".not." not in line and "/" in line]
        known = {}  # needle -> _found(); each is looked up once per block
        for number, found in pairs:
            for earlier, _ in found:
                if earlier not in known:
                    known[earlier] = _found(earlier, block, later, matched)
            if any(not known[earlier] for earlier, _ in found):
                yield number, "passes when the first text is missing (position -1): also assert that it was found"


TEST_PATH = re.compile(r"(^|/)(tests?|__tests__|specs?|e2e|fixtures?|__mocks__)/|(^|/)test_[^/]*$|[._](test|spec)\.[a-z]+$")
# A write into localStorage or sessionStorage: setItem(key, value), [key] = value or .key = value. Every script on the page can read it.
STORE = re.compile(r"""\b(?:localStorage|sessionStorage)\??(?:\.setItem\((.*)|\[([^\]]+\]\s*=(?!=).*)|\.(?!setItem\b)(\w+\s*=(?!=).*))""")
CREDENTIAL = re.compile(r"""(?i)(?<!csrf)(?<!xsrf)(?<!csrf_)(?<!csrf-)(?<!xsrf_)(?<!xsrf-)(?<!max)(?<!max_)token(?!iz|s?_?(?:count|used|usage|limit|budget))|jwt|bearer|passw|session_?(?:id|key|secret)|["'](?:session|auth)["']""")
# A web address without TLS on another machine (a one-word host such as a compose service name is left out).
PLAIN = re.compile(r"""\bhttp://(?!(?:localhost|127\.|0\.0\.0\.0)|[^/\s"'`]*\.localhost\b|host\.docker\.internal)[A-Za-z0-9-]+\.[A-Za-z0-9.-]+""")
CALL = re.compile(r"""\bfetch\(|\baxios\b|\b(?:requests|httpx|session|client|http)\.(?:get|post|put|patch|request)\(|\.open\(|\bcurl\s""")
SENDS = re.compile(r"""\.(?:post|put|patch)\(|["'](?:POST|PUT|PATCH)["']|\b(?:body|credentials)\s*:|\bAuthorization\b|\b(?:auth|data|json|files)=|\s(?:-d|-F|-T|-u|--data[a-z-]*|--form|--upload-file|--user)\s""")


# A comment, or (kept, group 1) a string: a `//` inside quotes is part of an address.
COMMENT = re.compile(r"""("(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|`(?:\\.|[^`\\])*`)|^\s*\*(?=\s|/|$).*|/\*.*?(?:\*/|$)|(?<!:)//.*|(?<!\S)#.*""")
# A write that empties the place: nothing secret is stored.
EMPTIED = re.compile(r"""\b(?:localStorage|sessionStorage)\??(?:\.setItem\([^,()]*,\s*(?:null|undefined|''|""|``)\s*\)|(?:\[[^\]]*\]|\.\w+)\s*=\s*(?:null|undefined|''|""|``)(?=\s*(?:[;,)}]|$)))""")
# A name that only holds the word: a design token, a colour, a switch that shows the password, a dismissed banner.
NOT_SECRET = re.compile(r"""(?i)\b(?:design[-_]?tokens?|(?:show|hide)[-_]?passw[\w-]*|[\w-]*(?:colou?r|banner|dismissed)[\w-]*)""")


def _code(text):
    """The line without its comments. ponytail: line by line, so a /* block */ line with no leading `*` is still read."""
    return COMMENT.sub(lambda m: m.group(1) or "", text)


def token_in_storage(path, line, after):
    """Return the message when a session or access token may be written to web storage (a test path is left out)."""
    found = STORE.search(EMPTIED.sub("", _code(line)))
    if not found or TEST_PATH.search(path) or not CREDENTIAL.search(NOT_SECRET.sub("", next(filter(None, found.groups()), ""))):
        return None
    return "a session or access token may be written to web storage, which every script on the page can read"


def plain_http_send(path, line, after):
    """Return the message when a call with a body or credentials goes to a plain http:// address on another machine.

    The call and the address are on one line; the body or credentials may follow in the next lines (`after()`, built only for a line that has both).
    """
    line = _code(line)
    if TEST_PATH.search(path) or not (PLAIN.search(line) and CALL.search(line) and SENDS.search(line + "\n" + after())):
        return None
    return "a body or credentials may go to a plain http:// address, readable on the way"


MAILTO = re.compile(r"""(?<!\()\bmailto:(?:[^"'`\s?]*?\$\{|["']\s*\+\s*(?=[A-Za-z_])|(?<=f["']mailto:)\{)\s*([\w$.?\[\]][^}\n]*)""")
# Names that say the value is the product's own or made up.
OWN = re.compile(r"(?i:support|mock|sample|demo)|^[A-Z][A-Z0-9_]*\b|^encodeURI")


def mailto_unencoded(path, line, after):
    """Return the message when a value goes into a mailto: link as it is (a test or sample path is left out)."""
    if TEST_PATH.search(path) or re.search(r"(?i)mock|prototype", path):
        return None
    if not any(not OWN.search(value) and "encodeURI" not in value for value in MAILTO.findall(line)):
        return None
    return "a value goes into a mailto: link without encoding: a ? or & in it adds a subject, a copy or a body"


IN_UPPER = re.compile(r"\sin\s+[A-Z][A-Z0-9_]{2}")  # cheap first look
IN_CONSTANT = re.compile(r"""(?<![\[\w.])(?:\(|&&|\|\||return|\?|=(?![=>])|!\()\s*!?\(?\s*(?!typeof\b)([a-z_$][\w$.]*)\s+in\s+([A-Z][A-Z0-9_]{2,})\b""")


def in_allow_list(path, line, after):
    """Return the message when `in` on a constant object decides whether a value is allowed."""
    if TEST_PATH.search(path) or not path.endswith(CODE[:8]) or re.match(r"\s*(?:for\b|//|\*|/\*)", line):
        return None
    if not IN_UPPER.search(line) or not IN_CONSTANT.search(line) or re.search(r"hasOwn|\.filter\(|\.sort\(|\bcontinue\b", line):
        return None
    return "`in` is also true for toString and constructor: use Object.hasOwn or a Set to allow a value"


RULES = (("stripped-identity", stripped_identity), ("token-in-web-storage", token_in_storage), ("plain-http-send", plain_http_send),
         ("mailto-unencoded", mailto_unencoded), ("in-allow-list", in_allow_list))

KEYHEADER = re.compile(r"""(?i)(["'])(?:x-[a-z0-9-]*(?:key|token|secret|auth)[a-z0-9-]*|api-?key|[a-z]+-api-(?:key|token))\1\s*(?::|\]\s*=(?!=))\s*(?!["'])[\w$({`f]""")
SEND = re.compile(r"""(?:\bfetch|\baxios(?:\.\w+)?|\brequests\.(?:get|post|put|patch|request|delete)|\burlopen)\s*(?:<[^()]*>)?\(\s*([^,)\n]*)""")
REDIRECT = re.compile(r"redirect|maxRedirects|follow_redirects")


def _fixed(url, text, depth=0):
    """True when the call's first argument is an https address written in this file, directly or through a name."""
    url = re.sub(r"^(?:urllib\.request\.)?Request\(\s*", "", url)
    if re.match(r"""f?["'`]https?://[\w.-]+""", url):
        return True
    name = re.match(r"""(?:f?`\$?\{|f["']\{)?([A-Za-z_$][\w$]*)""", url)
    if not name or depth > 2:
        return False
    value = re.search(rf"""(?<![\w$.]){re.escape(name[1])}\s*(?::\s*str(?:ing)?\s*)?=(?!=)\s*(\S[^\n]*)""", text)
    return bool(value) and _fixed(value[1], text, depth + 1)


def keyed_redirect(path, text):
    """Yield (line number, message) for a key in a custom header on a call that follows redirects."""
    if not path.endswith(CODE) or path.endswith((".sh", ".rb", ".php")) or TEST_PATH.search(path):
        return
    if not KEYHEADER.search(text):
        return
    lines = text.split("\n")
    for number, line in enumerate(lines, 1):
        if len(line) > 2000 or not KEYHEADER.search(line):
            continue
        near = "\n".join(lines[max(0, number - 9):number + 8])
        sends = [found[1] for found in SEND.finditer(near)]
        if sends and not REDIRECT.search(near) and not all(_fixed(url, text) for url in sends):
            yield number, "a redirect to another host keeps this key header: set how the call treats redirects"


# A rule runs only on a line that holds its word, so the scan stays about as fast as with one rule.
NEEDS = {"token-in-web-storage": "Storage", "plain-http-send": "http://", "mailto-unencoded": "mailto:", "in-allow-list": " in "}


HOSTFILES = CODE + (".md", ".mdx", ".rst", ".txt", ".json", ".yml", ".yaml", ".toml", ".ini", ".cfg", ".conf", ".env", ".xml")
URL = re.compile(r"""\bhttps?://(?:[^\s/?#"'`<>@]*@)?([A-Za-z0-9.-]+)(?![A-Za-z0-9.\-${}<%*_])""")
# Reserved, local and internal names are never sent out.
PRIVATE = re.compile(r"(^|\.)(example\.(com|net|org)|example|test|invalid|localhost|local|localdomain|localnet|internal|intra|intranet|lan|corp|home|private|priv|svc|cluster|consul|arpa|onion)$")
MAX_HOSTS = 200


def hosts(text):
    """Yield (line number, host) for each public-looking DNS name in a web address."""
    for number, line in enumerate(text.split("\n"), 1):
        for match in URL.finditer(line):
            host = match.group(1).rstrip(".").lower()
            if re.fullmatch(r"(?:[a-z0-9-]+\.)+(?:[a-z]{2,}|xn--[a-z0-9-]+)", host) and not PRIVATE.search(host):
                yield number, host


def exists(host):
    """True or False by the name service; None when it gives no clear answer."""
    try:
        socket.getaddrinfo(host, None)
        return True
    except socket.gaierror as error:
        return False if error.errno == socket.EAI_NONAME else None
    except (OSError, UnicodeError):
        return None


def dead_hosts(places):
    """Print rows for `places` ({host: [file, line, count]}). Without a working name service nothing is called dead."""
    if not places:
        return
    # An offline machine can answer "no such name" for everything, so a name that does exist is asked first.
    if exists("example.com") is not True:
        print(".\t0\tnot-checked\tname service gave no answer: web addresses were not checked", flush=True)
        return
    unclear = max(0, len(places) - MAX_HOSTS)
    for host, (path, number, count) in list(places.items())[:MAX_HOSTS]:
        answer = exists(host)
        if answer is None:
            unclear += 1
        elif not answer:
            more = f" ({count - 1} more places)" if count > 1 else ""
            print(f"{path}\t{number}\tdead-host\tno such name, no address found: {host}{more}", flush=True)
    if unclear:
        print(f".\t0\tnot-checked\t{unclear} host name(s) not checked (no clear answer, or over {MAX_HOSTS})", flush=True)


def scan(path, text):
    """Yield (line number, rule, message) for one file's text; at most one row per line and rule."""
    lines = text.split("\n")
    rules = [(rule, check, NEEDS.get(rule, "")) for rule, check in RULES if NEEDS.get(rule, "") in text]
    for number, line in enumerate(lines, 1):
        if len(line) > 2000:
            continue
        for rule, check, word in rules:
            if word not in line:
                continue
            # stripped-identity reads the whole file, the others may ask for the few lines after this one
            message = check(path, line, text if check is stripped_identity else lambda: "\n".join(lines[number:number + 4]))
            if message:
                yield number, rule, message
    for number, message in absent_passes(path, text):
        yield number, "absent-passes", message
    for number, message in keyed_redirect(path, text):
        yield number, "keyed-redirect", message


def main(argv=()):
    """Read paths on stdin and print the rows; an unreadable file becomes a `not-checked` row."""
    ask, places, read = "--hosts" in argv, {}, 0
    for path in sys.stdin.read().split("\n"):
        if not path.endswith(HOSTFILES if ask else CODE) or SKIPPED.search(path):
            continue
        try:
            with open(path, "rb") as handle:
                data = handle.read(2_000_001)
        except OSError as error:
            print(f"{path}\t0\tnot-checked\tunreadable: {error.strerror}", flush=True)
            continue
        if len(data) > 2_000_000:
            continue
        read += 1
        text = data.decode("utf-8", "replace")
        if path.endswith(CODE):
            for number, rule, message in scan(path, text):
                print(f"{path}\t{number}\t{rule}\t{' '.join(message.split())}", flush=True)
        if ask:
            for number, host in hosts(text):
                places.setdefault(host, [path, number, 0])[2] += 1
    dead_hosts(places)
    if not read:
        print("nothing checked: no file of a kind this reads on stdin", file=sys.stderr)


if __name__ == "__main__":
    main(sys.argv[1:])
