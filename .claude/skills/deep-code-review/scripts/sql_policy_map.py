#!/usr/bin/env python3
"""sql_policy_map.py DIR -- Postgres row policies that open a table to everyone, and SECURITY DEFINER functions that build SQL
from a parameter. Report-only, standard library only; reads .sql files, runs nothing.

Usage: python3 -I sql_policy_map.py DIR

Rows are `path:line: SEVERITY: rule: text`; stderr gets one summary line. Each policy and function is judged on its LAST
state, files read in migration order (inside one migrations folder: natural sort, Flyway `V<version>__` by version number and
`R__` last; DROP, ALTER and CREATE OR REPLACE count).
- HIGH `open-write-policy`: a permissive policy FOR UPDATE, DELETE or ALL (the default) TO public (the default), anon or
  authenticated with USING (true) or WITH CHECK (true).
- MED `anon-insert-policy`: a FOR INSERT policy TO public or anon WITH CHECK (true).
- HIGH `definer-dynamic-sql`: a SECURITY DEFINER function or procedure that runs EXECUTE on text joined from a parameter, on a parameter
  itself, or on format() with a parameter in %s. %I, %L, USING, quote_ident, quote_literal, quote_nullable and parameters of
  a number, uuid, boolean or date type are safe.
- NOT-CHECKED: a .sql file that was not read (not a regular file, over 1 MB, unreadable).
A row is a lead. SILENCE IS NOT PROOF: a condition other than literal `true`, a custom role, SQL built in another function or
run by the application, and a policy created from a string are not judged.
ponytail: text scan, not a SQL parser; state is kept per outermost folder with "migrat" in its name (without one, per folder),
so two folders that build one database are judged apart, which can add a row or miss one, and two databases under one such
folder are judged as one; table names drop only `public.`.
"""
import os, re, stat, sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from header_config import MAX_BYTES, PRUNE, relpath  # noqa: E402

TOKEN = re.compile(r"""--[^\n]*|/\*.*?\*/|\b[eE]'(?:\\.|''|[^'\\])*'|'(?:[^']|'')*'|"(?:[^"]|"")*"|\$(?P<tag>(?:[A-Za-z_]\w*)?)\$.*?\$(?P=tag)\$""", re.S)
NAME = r'(?:"[^"]*"|[\w$]+)'
QNAME = NAME + r"(?:\s*\.\s*" + NAME + r")?"
DOWNFILE = re.compile(r"\.down\.sql$|(?:^|/)down\.sql$|(?:^|/)(?:down|rollbacks?)/", re.I)
DOWNPART = re.compile(r"^--[ \t]*(?:\+goose[ \t]+Down|\+migrate[ \t]+Down|migrate:down)\b", re.I | re.M)
OPEN_ROLES = ("public", "anon", "authenticated")
SAFE_TYPE = re.compile(r"(?:(?:small|big)?(?:int(?:eger|[248])?|serial)|numeric|decimal|real|double precision|float[48]?|bool(?:ean)?|uuid|date|time(?:stamp(?:tz)?|tz)?(?: with(?:out)? time zone)?|interval|regclass)(?:\s*\(\s*\d+(?:\s*,\s*\d+)?\s*\))?(?:\s*\[\s*\d*\s*\])*", re.I)  # with a length or as an array
ALIASES = {"int": "integer", "int4": "integer", "int8": "bigint", "int2": "smallint", "varchar": "character varying", "bool": "boolean"}


def split(text):
    """(clean, mask): both as long as text. clean has comments blanked; mask also blanks what is inside quotes and $$ bodies."""
    clean, mask, last = [], [], 0
    for m in TOKEN.finditer(text):
        t = m.group(0)
        blank = re.sub(r"[^\n]", " ", t)
        if t.startswith(("--", "/*")): c = k = blank
        else:
            n = len(m.group("tag") or "") + 2 if t[0] == "$" else (2 if t[0] in "eE" else 1)
            end = n if t[0] == "$" else 1
            c, k = t, t[:n] + blank[n:-end] + t[-end:]
        clean.append(text[last:m.start()] + c)
        mask.append(text[last:m.start()] + k)
        last = m.end()
    return "".join(clean) + text[last:], "".join(mask) + text[last:]


def statements(clean, mask):
    """(offset, clean, mask) for each `;`-ended statement."""
    pos = 0
    for part in mask.split(";"):
        yield pos, clean[pos:pos + len(part)], part
        pos += len(part) + 1


def closer(mask, i):
    """Index of the parenthesis that closes the one at mask[i], or len(mask)."""
    depth = 0
    for j in range(i, len(mask)):
        depth += {"(": 1, ")": -1}.get(mask[j], 0)
        if depth == 0: return j
    return len(mask)


def items(clean, mask):
    """Top-level comma-separated parts, as (clean, mask) pairs."""
    depth, last = 0, 0
    for i, c in enumerate(mask + ","):
        depth += c in "(["
        depth -= c in ")]"
        if c == "," and depth <= 0:
            yield clean[last:i].strip(), mask[last:i].strip()
            last = i + 1


def norm(name):
    """An identifier as Postgres resolves it, without a leading `public.`."""
    parts = [p[1:-1] if p.startswith('"') else p.lower() for p in re.findall(NAME, name)]
    return ".".join(parts[1:] if len(parts) > 1 and parts[0] == "public" else parts)


def params(clean, mask):
    """([(name or None, type, is_input)]) of a function's argument list."""
    out = []
    for c, _ in items(clean, mask):
        c = re.split(r"(?i)\s+default\s+|\s*:?=\s*", c)[0].split()
        mode = c.pop(0).lower() if c and c[0].lower() in ("in", "out", "inout", "variadic") else "in"
        if not c: continue
        name = c.pop(0).strip('"').lower() if len(c) > 1 and c[0].lower() not in ("double", "character", "timestamp", "time", "bit", "national") else None
        kind = " ".join(c).lower().replace("pg_catalog.", "")
        out.append((name, ALIASES.get(kind, kind), mode != "out"))
    return out


def refs(mask, names):
    """True when one of names is used as a value (not as a field of a record, not after a cast to a safe type)."""
    for n in names:
        for m in re.finditer(r"(?<![\w$.])" + re.escape(n) + r"(?![\w$])", mask, re.I):
            cast = re.match(r"\s*::\s*(\w+)", mask[m.end():])
            if not (cast and SAFE_TYPE.fullmatch(cast.group(1))): return True
    return False


def unsafe(clean, mask, args, built):
    """True when the expression is SQL text made unsafely from args (parameters) or built (variables already so made)."""
    def wipe(s, a, b): return s[:a] + " " * (b - a) + s[b:]
    for m in reversed(list(re.finditer(r"(?i)\bquote_(?:ident|literal|nullable)\s*\(", mask))):
        e = closer(mask, m.end() - 1) + 1
        clean, mask = wipe(clean, m.start(), e), wipe(mask, m.start(), e)
    for m in reversed(list(re.finditer(r"(?i)\bformat\s*\(", mask))):
        e = closer(mask, m.end() - 1)
        a = list(items(clean[m.end():e], mask[m.end():e]))
        if a and re.fullmatch(r"(?:[eE]?'[^']*'\s*(?:\|\|\s*)?)+|\$(\w*)\$\s*\$\1\$", a[0][1]):
            next_arg = 1
            for pos, kind in re.findall(r"%(?:(\d+)\$)?-?(?:\*(?:\d+\$)?|\d+)?([sIL%])", a[0][0]):
                if kind == "%": continue
                i = int(pos) if pos else next_arg
                next_arg = i + 1
                if kind == "s" and i < len(a) and (refs(a[i][1], args) or refs(a[i][1], built)): return True
        elif any(refs(k, args) or refs(k, built) for _, k in a): return True
        clean, mask = wipe(clean, m.start(), e + 1), wipe(mask, m.start(), e + 1)
    if refs(mask, built): return True
    return refs(mask, args) and bool("||" in mask or re.search(r"(?i)\bconcat(?:_ws)?\s*\(", mask) or mask.strip().strip("()").lower() in {a.lower() for a in args})


def dynamic(body, args):
    """Offsets in body of each EXECUTE that runs SQL made unsafely from args."""
    clean, mask = split(body)
    built, out = set(), []
    for pos, c, k in statements(clean, mask):
        a = re.search(r":=|^\s*(?:(?:begin|then|else|loop)\s+)*[A-Za-z_]\w*\s*=(?![=>])", k, re.I)
        if a:
            head = re.split(r"(?i)\b(?:declare|begin|then|else|loop)\b|>>", k[:a.end()].rstrip(":= \t\n"))[-1]
            var = re.match(r"\s*([A-Za-z_]\w*)", head)
            if var and unsafe(c[a.end():], k[a.end():], args, built): built.add(var.group(1).lower())
        for m in re.finditer(r"(?i)\bexecute\b(?!\s+(?:function|procedure|on)\b)", k):
            stop, depth = len(k), 0
            for t in re.finditer(r"(?i)[()]|\b(?:using|into|loop)\b", k[m.end():]):
                if t.group(0) in "()": depth += 1 if t.group(0) == "(" else -1
                elif depth == 0: stop = m.end() + t.start(); break
            if unsafe(c[m.end():stop], k[m.end():stop], args, built): out.append(pos + m.start())
    return out


class State:
    """Policies and functions of one migrations folder, as the files read so far leave them."""
    def __init__(self):
        self.policies, self.functions = {}, {}

    def read(self, rel, text, first=1):
        """Apply one SQL text; first is the line number of its first line."""
        clean, mask = split(text)
        line = lambda i: first + text.count("\n", 0, i)
        for pos, c, k in statements(clean, mask):
            def find(rx): return re.search(rx, k, re.I)
            def grab(m, g): return norm(c[m.start(g):m.end(g)])
            if re.match(r"\s*do\b", k, re.I):
                body = re.search(r"\$(\w*)\$(.*?)\$\1\$", c, re.S)
                if body: self.read(rel, body.group(2), line(pos + body.start(2)))
                continue
            m = find(r"\b(create|alter)\s+policy\s+(%s)\s+on\s+(%s)" % (NAME, QNAME))
            if m: self.policy(c, k, m, (grab(m, 3), grab(m, 2)), (rel, line(pos + m.start())))
            m = find(r"\bdrop\s+policy\s+(?:if\s+exists\s+)?(%s)\s+on\s+(%s)" % (NAME, QNAME))
            if m: self.policies.pop((grab(m, 2), grab(m, 1)), None)
            m = find(r"\bdrop\s+table\s+(?:if\s+exists\s+)?(%s(?:\s*,\s*%s)*)" % (QNAME, QNAME))
            if m:
                gone = {norm(t) for t in c[m.start(1):m.end(1)].split(",")}
                self.policies = {key: v for key, v in self.policies.items() if key[0] not in gone}
            m = find(r"\balter\s+table\s+(?:if\s+exists\s+)?(?:only\s+)?(%s)\s+rename\s+to\s+(%s)" % (QNAME, NAME))
            if m:
                old, new = grab(m, 1), grab(m, 2)
                new = old.rsplit(".", 1)[0] + "." + new if "." in old else new
                self.policies = {(new if t == old else t, n): v for (t, n), v in self.policies.items()}
            self.function(c, k, pos, line)

    def policy(self, c, k, m, key, at):
        """CREATE POLICY or ALTER POLICY at match m."""
        tail_c, tail = c[m.end():], k[m.end():]
        rename = re.match(r"\s*rename\s+to\s+(%s)" % NAME, tail, re.I)
        if rename:
            if key in self.policies: self.policies[(key[0], norm(tail_c[rename.start(1):rename.end(1)]))] = self.policies.pop(key)
            return
        exprs = {}
        for word, rx in (("using", r"\busing\s*\("), ("check", r"\bwith\s+check\s*\(")):
            e = re.search(rx, tail, re.I)
            if e: exprs[word] = (e.start(), tail_c[e.end():closer(tail, e.end() - 1)])
        head = tail[:min([v[0] for v in exprs.values()], default=len(tail))]
        p = {"cmd": "all", "roles": ["public"], "restrictive": False, "using": False, "check": False}
        if m.group(1).lower() == "alter":
            if key not in self.policies: return
            p = dict(self.policies[key])
        else:
            cmd = re.search(r"\bfor\s+(all|select|insert|update|delete)\b", head, re.I)
            p["cmd"] = cmd.group(1).lower() if cmd else "all"
            p["restrictive"] = bool(re.search(r"\bas\s+restrictive\b", head, re.I))
        to = re.search(r"\bto\s+((?:%s\s*,\s*)*%s)" % (NAME, NAME), head, re.I)
        if to: p["roles"] = [norm(r) for r in tail_c[to.start(1):to.end(1)].split(",")]
        for word, (_, e) in exprs.items(): p[word] = bool(re.fullmatch(r"(?i)[\s()]*true(?:\s*::\s*bool(?:ean)?)?[\s()]*", e))
        p["at"] = at
        self.policies[key] = p

    def function(self, c, k, pos, line):
        """CREATE, ALTER or DROP FUNCTION in one statement."""
        def sig(name, ps): return (norm(name), tuple(t for _, t, inp in ps if inp))
        def arglist(i):  # the argument list whose "(" is at k[i]
            e = closer(k, i)
            return params(c[i + 1:e], k[i + 1:e]), e + 1
        m = re.search(r"\bcreate\s+(?:or\s+replace\s+)?(?:function|procedure)\s+(%s)\s*\(" % QNAME, k, re.I)
        if m:
            ps, end = arglist(m.end() - 1)
            body = re.compile(r"\$(\w*)\$(.*?)\$\1\$", re.S).search(c, end) or re.compile(r"(?i)\bas\s+(')((?:[^']|'')*)'").search(c, end)
            names = [n for n, t, inp in ps if inp and n and not SAFE_TYPE.fullmatch(t)]
            names += ["$%d" % i for i, (_, t, _inp) in enumerate([p for p in ps if p[2]], 1) if not SAFE_TYPE.fullmatch(t)]
            hits = dynamic(body.group(2).replace("''", "'") if body.group(1) == "'" else body.group(2), names) if body and names else []
            start = line(pos + body.start(2)) if body else 0
            text = body.group(2) if body else ""
            self.functions[sig(c[m.start(1):m.end(1)], ps)] = {"definer": bool(re.search(r"\bsecurity\s+definer\b", k, re.I)),
                "lines": [start + text.count("\n", 0, h) for h in hits[:1]], "at": line(pos + m.start()), "rel": self.rel}
        verb = re.search(r"\b(alter|drop)\s+(?:function|procedure)\s+(?:if\s+exists\s+)?", k, re.I)
        if not verb: return
        i = verb.end()
        while True:
            m = re.compile(r"\s*(%s)\s*(\()?" % QNAME).match(k, i)
            if not m: return
            name, wanted, i = c[m.start(1):m.end(1)], None, m.end()
            if m.group(2):
                ps, i = arglist(m.end() - 1)
                wanted = sig(name, ps)
            keys = [key for key in self.functions if (key == wanted if wanted else key[0] == norm(name))]
            if verb.group(1).lower() == "alter":
                flag = re.search(r"\bsecurity\s+(definer|invoker)\b", k[i:], re.I)
                for key in keys if flag else []: self.functions[key] = dict(self.functions[key], definer=flag.group(1).lower() == "definer")
                return
            for key in keys: del self.functions[key]
            comma = re.compile(r"\s*,").match(k, i)
            if not comma: return
            i = comma.end()

    def rows(self):
        """(path, line, severity, rule, text) of the state left."""
        for (table, name), p in self.policies.items():
            if p["restrictive"] or not (p["using"] or p["check"]): continue
            who = [r for r in p["roles"] if r in OPEN_ROLES]
            cond = "USING (true)" if p["using"] else "WITH CHECK (true)"
            label = 'policy "%s" on %s (FOR %s TO %s)' % (name, table, p["cmd"].upper(), ", ".join(p["roles"]))
            if who and p["cmd"] in ("update", "delete", "all"):
                yield (*p["at"], "HIGH", "open-write-policy", "%s has %s: check who may write here" % (label, cond))
            elif p["cmd"] == "insert" and p["check"] and {"public", "anon"} & set(who):
                yield (*p["at"], "MED", "anon-insert-policy", "%s lets anonymous users insert any row: check that this is meant" % label)
        for (name, _), f in self.functions.items():
            if f["definer"]:
                for at in f["lines"]:
                    yield (f["rel"], at, "HIGH", "definer-dynamic-sql", "SECURITY DEFINER function %s runs SQL text made from a parameter: use %%I, %%L or USING" % name)


def files(root):
    """(folder group, natural sort key, relative path, reason it cannot be read or None) for each .sql file to judge."""
    def natural(s): return [(0, int(x), "") if x.isdigit() else (1, 0, x) for x in re.split(r"(\d+)", s) if x]
    out = []
    for dp, dn, fn in os.walk(root):
        dn[:] = [d for d in dn if d not in PRUNE]
        for f in fn:
            path = os.path.join(dp, f)
            rel = os.path.relpath(path, root).replace(os.sep, "/")
            if not f.lower().endswith(".sql") or DOWNFILE.search(rel): continue
            parts = rel.split("/")[:-1]
            last = next((i for i, p in enumerate(parts) if "migrat" in p.lower()), len(parts) - 1)  # outermost: a migration's own folder can say "migrat" too
            group, flyway = "/".join(parts[:last + 1]), re.match(r"(?:V(\d+(?:[._]\d+)*)|R)__", f, re.I)
            if not flyway: key = natural(rel)
            elif flyway[1]: key = natural(group + "/V" if group else "V") + [(0, int(n), "") for n in re.split("[._]", flyway[1])] + [(-1, 0, rel)]
            else: key = [(2, 0, rel)]
            try:
                st = os.lstat(path)
                why = "not a regular file, not read" if not stat.S_ISREG(st.st_mode) else "file over 1 MB not read" if st.st_size > MAX_BYTES else None
            except OSError: why = "file not readable"
            out.append((group, key, rel, why))
    return sorted(out, key=lambda x: x[:2])


def main(argv):
    """Scan argv[1], print the rows and the stderr summary; return 0, or 2 on a usage error."""
    if len(argv) != 2 or not os.path.isdir(argv[1]):
        print("usage: sql_policy_map.py DIR", file=sys.stderr)
        return 2
    root, states, rows, found = argv[1], {}, [], files(argv[1])
    for group, _, rel, why in found:
        if not why:
            try:
                with open(os.path.join(root, rel), encoding="utf-8-sig", errors="replace") as fh: text = fh.read()
            except OSError: why = "file not readable"
        if why:
            rows.append((rel, 1, "NOT-CHECKED", None, why))
            continue
        state = states.setdefault(group, State())
        state.rel = rel
        state.read(rel, DOWNPART.split(text)[0])
    rows += [r for s in states.values() for r in s.rows()]
    for rel, at, sev, rule, msg in sorted(rows, key=lambda r: (r[0], r[1], r[4])):
        print("%s:%d: %s: %s%s" % (relpath(os.path.join(root, rel), root), at, sev, rule + ": " if rule else "", " ".join(msg.split())))  # a quoted name can hold a newline: it must not start a row
    n = [sum(r[2] == s for r in rows) for s in ("HIGH", "MED")]
    print("sql-policy: %d files, %d HIGH, %d MED; silence is not proof" % (len(found), *n) if found else "sql-policy: no SQL files", file=sys.stderr)
    return 0


if __name__ == "__main__": sys.exit(main(sys.argv))
