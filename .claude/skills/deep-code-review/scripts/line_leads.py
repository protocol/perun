#!/usr/bin/env python3
"""line_leads.py - small one-line checks over changed files. Leads to verify, never findings.

Input: paths on stdin, one per line, relative to the cwd.
Output: one TSV row on stdout, flushed per row: `file<TAB>line<TAB>rule<TAB>message`; nothing when there is nothing.

`stripped-identity`: a line that removes everything but letters and digits from a user, account, owner or tenant name
and assigns, compares or indexes with the result on that same line.
`dead-host` (only with `--hosts`): a web address in a changed readme, code or settings file whose host name the name
service says does not exist (no address found). Sends each public-looking host name to the
resolver of this machine and nothing else; no page is requested. One row per host, at its first place, at most 200 hosts.
A resolver that does not answer gives one `not-checked` row, never a "does not exist".
Test and fixture paths are read like any other; third_party/, Pods/, bower_components/, *.min.js, files over 2 MB and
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


RULES = (("stripped-identity", stripped_identity),)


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
    for number, line in enumerate(text.split("\n"), 1):
        if len(line) > 2000:
            continue
        for rule, check in RULES:
            message = check(path, line, text)
            if message:
                yield number, rule, message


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
