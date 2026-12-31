#!/usr/bin/env python3
"""Offline dependency-risk leads for a diff: new or changed dependencies only.

Usage: dep_risk.py --base REF < files   (one changed manifest path per line, run from the repo root)
Output: TSV rows `file<TAB>line<TAB>rule<TAB>message` on stdout; exit 0 even with leads.

Rules (every row is a lead for a reviewer, never a verdict; no network, no registry, no paid API):
  typosquat-near  a new name one edit away from a bundled popular name (separators ignored)
  vcs-or-url-dep  a git, URL, file or owner/repo shorthand spec: it bypasses registry integrity checks (silent for a package.json
                  file:/link: spec on a same-named folder inside the project that runs nothing on install: local_folder)
  unpinned-dep    npm "*", "latest" or empty; a requirements line with no == pin (requirements*.txt, package.json)
  dependency-confusion  a requirements --index-url / --extra-index-url / -i line
  npm-alias       an "npm:" alias spec (a different package under this name); workspace: specs are fine
  install-script  package.json preinstall/install/postinstall/prepare, or a setup.py cmdclass override, added or changed
  not-checked     a manifest that could not be read or parsed (never read as clean)
Manifests: package.json (dependencies, devDependencies, optionalDependencies, peerDependencies, overrides, resolutions;
bundled names get the typosquat check), requirements*.txt, pyproject.toml ([project] only: typosquat + vcs; a Poetry or PDM
dependency table is a not-checked row), setup.py (cmdclass only). pyproject.toml needs Python >= 3.11 (tomllib); older is a not-checked row.
Maintenance signals (age, last release, owners) are not derivable offline, so they are out of scope here.
"""
import hashlib, json, os, re, subprocess, sys

NPM = "react react-dom lodash express axios chalk commander debug moment request webpack typescript eslint prettier jquery vue next jest mocha underscore async bluebird colors uuid dotenv cors mongoose redux yargs semver glob rimraf minimist tslib babel-core core-js".split()
PYPI = "requests numpy pandas django flask urllib3 boto3 botocore setuptools pip wheel pytest scipy matplotlib pillow cryptography pyyaml jinja2 click certifi idna six python-dateutil sqlalchemy tensorflow beautifulsoup4 colorama jsonschema paramiko lxml selenium openpyxl psycopg2 aiohttp".split()
STRIP = re.compile(r"[-_.]+")
# a net for text that other tools quote: when in doubt it hides, a placeholder such as `${X}` too, because a password can look like one
SIGNIN = re.compile(r"""(?:(?<=//)|(?<=\\/\\/))(?:\{\{[^{}\n/]*\}\}|(?!\{\{[^{}\n/]*\}\})[^/\s"'`])*@""")  # `//` (or `\/\/`) to the last `@` before a `/`, blank or quote; `{{ x }}` may hold blanks
# the value of a query or `#` parameter named like a secret, or of an npm `_auth`, `_authToken`, `_password` setting (also as JSON, or after a blank)
SECRETQ = re.compile(r"""((?:(?:[?&;#]|\\u0026)(?:(?=[\w.\-]*(?:token|secret|passw(?:or)?d|pwd|api[_-]?key|access[_-]?key|signature))[\w.\-]+|key|sig|auth)="""
                     r"""|(?<![\w.\-])(?:_authtoken|_auth|_password)["']?(?:[ \t]*[=:][ \t]*|[ \t]+))["']?)[^&#\s"'`=][^&#\s"'`]*""", re.I)


def redact(text):
    """`text` with the sign-in of every `//` address as `***@` and the value of a secret-named parameter or npm setting as `***`. A list of forms,
    so no proof: a command option, a header, a path, an unlisted name or a sign-in without `//` stays. This script's own rows do not rest on it,
    see host(). Call it before any cut: a cut secret is no longer found."""
    return SECRETQ.sub(r"\1***", SIGNIN.sub("***@", text))


def lev1(a, b):
    """True when a and b differ by exactly one insert, delete, substitute or adjacent swap."""
    if a == b or abs(len(a) - len(b)) > 1:
        return False
    if len(a) == len(b):
        d = [i for i in range(len(a)) if a[i] != b[i]]
        return len(d) == 1 or (len(d) == 2 and d[1] == d[0] + 1 and a[d[0]] == b[d[1]] and a[d[1]] == b[d[0]])
    s, l = sorted((a, b), key=len)
    return any(l[:i] + l[i + 1:] == s for i in range(len(l)))


def squat(name, eco):
    """The popular name `name` imitates, or None. Exact (or, for PyPI, separator-normalized) matches are the real package."""
    n = name.lower()
    if n.startswith("@"):
        return None  # scoped npm names are owned by their scope
    for t in NPM if eco == "npm" else PYPI:
        if (STRIP.sub("-", n) if eco == "pypi" else n) == (STRIP.sub("-", t) if eco == "pypi" else t):
            return None
    for t in NPM if eco == "npm" else PYPI:
        a, b = STRIP.sub("", n), STRIP.sub("", t)
        sib = lambda x, y: len(x) == len(y) + 1 and x[-1] in "s0123456789" and x[:-1] == y  # plural or version sibling (color/colors, boto/boto3): a real package
        if len(b) >= 5 and not sib(a, b) and not sib(b, a) and (a == b or lev1(a, b)):
            return t
    return None


def spec_rules(name, spec, eco):
    """Rule names for one (name, spec) pair; spec is a version/range string."""
    s, out = spec.strip(), []
    if re.match(r"(git\+|git:|git@|ssh:|https?:|file:|github:|gitlab:|bitbucket:|link:|\.{0,2}/)", s) or (eco == "npm" and re.fullmatch(r"[\w.-]+/[\w.-]+(#.*)?", s)):
        out.append("vcs-or-url-dep")
    elif eco == "npm" and s.startswith("npm:"):
        out.append("npm-alias")
    elif eco == "npm" and s in ("", "*", "latest", "x"):
        out.append("unpinned-dep")
    return out


def host(spec):
    """` from HOST` for a spec with an address, ` from a local path` for a path, else empty: all that a row says about where a dependency comes
    from. HOST is what pip, npm and git take as the host. An address where that is in doubt (`?`, `#`, `\\` or a blank before an `@`) and a host without a
    dot give none. With a bare `/` in the password the part before it is the host, for them too. `github:` and its like name the source."""
    a = re.match(r"(?:[^:/$]*[\s=\"'@])?(?![\w+]*file:)[\w+.-]+://([^/]*)/", spec)  # what stands between the first `//` and the next `/`; without that `/` the address is cut off
    user, _, h = a[1].rpartition("@") if a else ("", "", "")
    doubt = a and (re.search(r"[?#\\\s]", a[1]) and "@" in spec[a.end():]  # `https://pw#/x@host`: the first `/` comes before the `@`
                   or "://" in spec[a.end():]  # two addresses on one line: pip takes the last `-i`
                   or ":" in user and "ssh:" in a[0])  # npm hands `git+ssh://x:y@host/p` to git as `x:y@host/p`: git calls x
    m = not (doubt or re.search(r"[?#\\\s]", user)) and re.match(r"([\w-]+(?:\.[\w-]+)+)(?:[:?# ]|$)", h) or re.match(r"(github|gitlab|bitbucket):", spec)
    return f" from {m[1]}" if m else " from a local path" if re.match(r"(-e\s+)?(file:|link:|\.{0,2}/)", spec) else ""


def apart(seen, row, text):
    """What to add to `row` (a tuple, its message last) when the message leaves out `text`, what the scanned file says there; empty when it quotes it.
    The hub prints equal rows once, so the second text behind an equal row gets ` (no. 2 here)`. audit_sweep.py sets REVIEW_ROW_KEY=1 and prints no
    message: it gets a hash of the text without its sign-in, so that a swapped address or command is a new finding. No hash without that variable,
    because a weak password could be guessed from it. seen: one dict for each run."""
    text = " ".join(text.split())
    if text in row[-1]:
        return ""
    if os.environ.get("REVIEW_ROW_KEY") == "1":
        plain = re.sub(r"(?<=//)(?<!ssh://)[A-Za-z0-9._~%:+-]*@", "***@", text)  # only a plain sign-in: with `?`, `#`, `;` or `$(` in it, it is another host or a command
        return " #" + hashlib.sha256(ascii(plain).encode()).hexdigest()[:16]
    had = seen.setdefault(row, {})
    n = had.setdefault(text, len(had) + 1)
    return f" (no. {n} here)" if n > 1 else ""


def local_folder(manifest, name, spec):
    """True when a file:/link: spec of `manifest` resolves, symlinks followed, to a folder below the working directory (the project)
    whose package.json has the name `name` and nothing that runs on install (preinstall, install, postinstall, prepare, or a
    binding.gyp, which npm builds). Anything unreadable is False. Reads only."""
    m = re.match(r"(?:file|link):(.+)", spec.strip())
    if not m:
        return False
    root = os.path.realpath(".")
    folder = os.path.realpath(os.path.join(os.path.dirname(manifest), m[1]))
    pj = os.path.realpath(os.path.join(folder, "package.json"))
    if not (folder.startswith(root + os.sep) and pj.startswith(root + os.sep)) or os.path.exists(os.path.join(folder, "binding.gyp")):
        return False
    try:
        with open(pj, encoding="utf-8") as f:
            d = json.load(f)
        return d["name"] == name and not {"preinstall", "install", "postinstall", "prepare"} & set(d.get("scripts") or {})
    except (OSError, ValueError, KeyError, TypeError):
        return False


def git(*a):
    r = subprocess.run(["git", *a], capture_output=True, text=True)
    return r.stdout if r.returncode == 0 else None


def lineof(text, needle):
    for i, ln in enumerate(text.split("\n"), 1):
        if needle in ln:
            return i
    return 0


def pkg_json(f, base, row):
    cur = json.loads(open(f, encoding="utf-8").read())
    old = {}
    prev = git("show", f"{base}:./{f}")
    if prev:
        try:
            old = json.loads(prev)
        except ValueError:
            pass
    text = open(f, encoding="utf-8").read()
    for sec in ("dependencies", "devDependencies", "optionalDependencies", "peerDependencies", "overrides", "resolutions"):
        for n, v in (cur.get(sec) or {}).items():
            if not isinstance(v, str) or v == (old.get(sec) or {}).get(n):
                continue
            ln, key = lineof(text, json.dumps(n)), re.match(r"[@\w./^~*>-]*", n)[0]  # a key of overrides or resolutions may hold a spec
            t = squat(n, "npm")
            if t:
                row(f, ln, "typosquat-near", f"{n} is one edit from the popular package {t}; confirm it is the intended name [heuristic]")
            for r in spec_rules(n, v, "npm"):
                if r == "vcs-or-url-dep" and local_folder(f, n, v):
                    continue
                src = host(v) if r == "vcs-or-url-dep" else "@" + re.match(r"(npm:)?[@\w./^~*-]*", v.strip())[0]
                row(f, ln, r, f"{key}{src} ({sec}): " + ("fetched from a git/URL/path source, outside registry integrity checks" if r == "vcs-or-url-dep" else "floating spec: any published version installs" if r == "unpinned-dep" else "npm: alias installs a different package under this name"), f"{n}@{v}")
    for sec in ("bundleDependencies", "bundledDependencies"):
        new, prev_l = cur.get(sec), old.get(sec)
        for n in new if isinstance(new, list) else []:  # `true` is a legal bundleDependencies value
            t = isinstance(n, str) and n not in (prev_l if isinstance(prev_l, list) else []) and squat(n, "npm")
            if t:
                row(f, lineof(text, json.dumps(n)), "typosquat-near", f"{n} ({sec}) is one edit from the popular package {t}; confirm it is the intended name [heuristic]")
    for k in ("preinstall", "install", "postinstall", "prepare"):
        v = (cur.get("scripts") or {}).get(k)
        if isinstance(v, str) and v != (old.get("scripts") or {}).get(k):
            row(f, lineof(text, json.dumps(k)), "install-script", f"scripts.{k} runs on every consumer install: read it", f"`{v}`")


REQ = re.compile(r"^\s*(?:-e\s+)?([A-Za-z0-9][A-Za-z0-9._-]*)\s*(\[[^\]]*\])?\s*(.*)$")


def pip_line(f, ln, line, row, strict, goes_on=False):
    """The rows for one requirements line. goes_on: the line before it ends in a backslash. pip joins the two, so this one can start in the middle of a
    password and its first word is not named."""
    s, code = line.split("#")[0].strip(), re.sub(r"(^|\s)#.*", "", line).strip()  # code: without its comment, by pip's rule: `#egg=x` inside an address is none
    if x := re.match(r"(--(extra-)?index-url|-i)\b", s):
        row(f, ln, "dependency-confusion", f"`{x[1]}`{host(code)}: a package index override; a same-named package on a public index can win over a private one", code)
        return
    if not s or s.startswith(("-r", "-c", "--")):
        return
    vcs = bool(re.match(r"(-e\s+)?(git\+|https?:|file:|\.{0,2}/)", s) or " @ " in s)
    m = REQ.match(s)
    name = m[1] if m and not goes_on else None
    if vcs:
        row(f, ln, "vcs-or-url-dep", f"{name if name and ' @ ' in s else 'a dependency'}{host(code)}: fetched from a git/URL/path source, outside registry integrity checks", code)
    if not m:
        return
    t = squat(m[1], "pypi")
    if t:
        row(f, ln, "typosquat-near", f"{name or 'a name on this line'} is one edit from the popular package {t}; confirm it is the intended name [heuristic]", "" if name else code)
    if strict and not vcs and not re.search(r"===?|--hash", m.group(3) + " " + line):
        row(f, ln, "unpinned-dep", f"{name or 'a dependency'}: no == pin, any release installs", "" if name else code)


def added(f, base):
    """(line number, text) for lines this diff adds to f; the whole file when base has none."""
    if git("cat-file", "-e", f"{base}:./{f}") is None:  # untracked or new since base: git diff shows nothing, so read it whole
        return list(enumerate(open(f, encoding="utf-8").read().split("\n"), 1))
    d = git("diff", "-U0", "--no-color", base, "--", f)
    if d is None:
        raise OSError("git diff failed")
    out, n = [], 0
    for ln in d.split("\n"):
        m = re.match(r"@@ -\S+ \+(\d+)", ln)
        if m:
            n = int(m.group(1))
        elif ln.startswith("+") and not ln.startswith("+++"):
            out.append((n, ln[1:]))
            n += 1
    return out


def main():
    base = sys.argv[sys.argv.index("--base") + 1] if "--base" in sys.argv else "HEAD"
    rows, seen = [], {}
    row = lambda f, l, r, m, left="": rows.append("\t".join((f, str(l), r, redact(re.sub(r"\s+", " ", m)))) + apart(seen, (f, l, r, m), left))  # a tab or newline in a spec would split the TSV row and drop the lead; left: see apart()
    paths = [x.strip() for x in sys.stdin if x.strip()]
    if not paths:
        print("nothing checked: no paths on stdin", file=sys.stderr)
        return 2
    manifests = 0
    for f in paths:
        b = os.path.basename(f)
        manifests += b in ("package.json", "setup.py", "pyproject.toml") or bool(re.fullmatch(r"[^/]*requirements[^/]*\.txt", b))
        try:
            if b == "package.json":
                pkg_json(f, base, row)
            elif re.fullmatch(r"[^/]*requirements[^/]*\.txt", b):
                lines = ["", *open(f, encoding="utf-8", errors="replace").read().split("\n")]
                for n, t in added(f, base):
                    before = lines[n - 1].strip()
                    pip_line(f, n, t, row, True, before.endswith("\\") and before[0] != "#")
            elif b == "setup.py":
                for n, t in added(f, base):
                    if re.search(r"\bcmdclass\b", t):
                        row(f, n, "install-script", "setup.py cmdclass overrides an install/build command: it runs code on the consumer's machine at install")
            elif b == "pyproject.toml":
                import tomllib
                d = tomllib.load(open(f, "rb"))
                p = d.get("project", {})
                tl = d.get("tool", {})
                if "dependencies" in tl.get("poetry", {}) or "dev-dependencies" in tl.get("pdm", {}):
                    row(f, 0, "not-checked", "dep-risk does not read [tool.poetry] or [tool.pdm] dependency tables: check them by hand")
                want = {STRIP.sub("-", m.group(1).lower()) for _, t in added(f, base) for q in re.findall(r'"([^"]+)"', t) if (m := REQ.match(q))}
                for dep in [*p.get("dependencies", []), *[x for v in p.get("optional-dependencies", {}).values() for x in v]]:
                    if (m := REQ.match(dep)) and STRIP.sub("-", m.group(1).lower()) in want:
                        pip_line(f, lineof(open(f, encoding="utf-8").read(), dep), dep, row, False)
        except Exception as e:  # unreadable, unparseable, or no tomllib: say so, never read as clean
            row(f, 0, "not-checked", f"dep-risk could not read {f}: {type(e).__name__}")
    print("\n".join(rows))
    if not manifests:
        print("not applicable: 0 of %d files" % len(paths), file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
