#!/usr/bin/env python3
"""moved_code.py BASE HEAD: check the claim "this change only moves Python code" by syntax tree.

Compares the top-level functions and classes of every changed .py file in the two commits. Comments, blank lines and
formatting do not count; decorators, default values and docstrings do. Other top-level statements are compared as a
whole across the changed files; changed imports are only listed, so read them. Prints one line per definition that is
moved unchanged, changed, added or removed.
Exit 0: every change to Python code is a move. Exit 1: it is not. Exit 2: git or parse error. Exit 3: nothing else
found, but some changed files are not Python (or none is), so they were not checked.
Limits: the same code can behave differently in a new module (other globals, other import order). Side effects: none
(read-only git).
"""
import ast
import collections
import subprocess
import sys

DOCS = (".md", ".rst", ".txt")  # a note beside a move does not block the proof
DEFS = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)


def git(*args):
    return subprocess.run(["git", *args], check=True, capture_output=True).stdout


def read(commit, path, whole_file):
    """(definitions, other statements, imports) of `path` at `commit`, as Counters; `whole_file` means the file was
    added or deleted, so its module docstring is not counted."""
    body = ast.parse(git("cat-file", "blob", f"{commit}:{path}"), path).body
    if whole_file and body and isinstance(body[0], ast.Expr) and isinstance(getattr(body[0].value, "value", None), str):
        body = body[1:]
    defs, other, imports = collections.Counter(), collections.Counter(), collections.Counter()
    for node in body:
        if isinstance(node, DEFS):
            defs[(node.name, ast.dump(node))] += 1
        else:
            (imports if isinstance(node, (ast.Import, ast.ImportFrom)) else other)[ast.dump(node)] += 1
    return defs, other, imports


def main(argv):
    if len(argv) != 3:
        print("usage: moved_code.py BASE HEAD", file=sys.stderr)
        return 2
    left, arrived, gone_other, new_other, imports, skipped, checked = [], [], {}, {}, [], [], 0
    try:
        base, head = (git("rev-parse", "--verify", "--end-of-options", r + "^{commit}").decode().strip() for r in argv[1:])
        out = git("diff", "--name-status", "--no-renames", "-z", base, head).decode("utf-8", "surrogateescape").split("\0")
        for status, path in zip(out[::2], out[1::2]):
            if not path.endswith(".py"):
                if not path.lower().endswith(DOCS):
                    skipped.append(path)
                continue
            checked += 1
            empty = (collections.Counter(),) * 3
            old = empty if status == "A" else read(base, path, status == "D")
            new = empty if status == "D" else read(head, path, status == "A")
            left += [(n, d, path) for n, d in (old[0] - new[0]).elements()]
            arrived += [(n, d, path) for n, d in (new[0] - old[0]).elements()]
            gone_other.update({s: path for s in old[1] - new[1]})
            new_other.update({s: path for s in new[1] - old[1]})
            if old[2] != new[2]:
                imports.append(path)
    except (subprocess.CalledProcessError, SyntaxError, ValueError) as e:
        print(f"moved_code: cannot check: {getattr(e, 'stderr', b'').decode(errors='replace').strip() or e}", file=sys.stderr)
        return 2
    lines, broken = [], False
    for name, dump, path in list(left):
        hit = next((a for a in arrived if a[:2] == (name, dump) and a[2] != path), None)
        if hit:
            lines.append(f"moved unchanged: {name} ({path} -> {hit[2]})")
            arrived.remove(hit)
            left.remove((name, dump, path))
    for name, dump, path in left:
        hit = next((a for a in arrived if a[0] == name), None)
        if hit:
            arrived.remove(hit)
        lines.append(f"changed: {name} ({path} -> {hit[2]})" if hit else f"removed: {name} ({path})")
        broken = True
    lines += [f"added: {name} ({path})" for name, _, path in arrived]
    # ponytail: other statements are matched as a set, not counted; count them if a duplicated statement ever matters
    differ = sorted({p for s, p in gone_other.items() if s not in new_other} | {p for s, p in new_other.items() if s not in gone_other})
    lines += [f"changed: other top-level code ({p})" for p in differ]
    lines += [f"read yourself: imports changed ({p})" for p in imports]
    lines += [f"not checked: {p}" for p in skipped]
    broken = broken or bool(arrived or differ)
    code = 1 if broken else 3 if skipped or not checked else 0
    verdict = {0: "only moves code", 1: "NOT only a move", 3: "not checked in full"}[code]
    print("\n".join(lines + [f"moved_code: {verdict}; {checked} Python files checked, {len(skipped)} other files not checked"]))
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv))
