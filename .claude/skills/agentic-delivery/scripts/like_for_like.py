#!/usr/bin/env python3
"""like_for_like.py - compare two probe run records and list the fields that differ.

  like_for_like.py <PASS.json> <FAIL.json>

Each file is one JSON object: credential_class, env, route, method (non-empty strings) and
headers (optional list of header names; case-insensitive, order and duplicates ignored; values are never compared).
method is upper-cased; credential_class and env are lower-cased. route is the scheme+host+path as sent, compared
verbatim (query and trailing slash count), so normalise it before writing the record.
Output: `like for like`, or one `differs: <field>: <a> != <b>` line per differing field.
Exit: 0 like for like; 1 they differ (the failure is NOT yet a regression: rerun with the passing run's conditions);
2 an unreadable file, invalid JSON, a non-object, or a missing or non-string field.
Side effects: none (read-only).
"""
import json
import sys

FIELDS = ("credential_class", "env", "route", "method")


def load(path):
    """Return {field: value} for one run record; raise ValueError naming the problem."""
    try:
        with open(path, encoding="utf-8") as f:
            rec = json.load(f)
    except (OSError, ValueError) as e:  # ValueError covers JSONDecodeError and bad UTF-8
        raise ValueError(f"{path}: {e}")
    if not isinstance(rec, dict):
        raise ValueError(f"{path}: not a JSON object")
    for k in FIELDS:
        if not isinstance(rec.get(k), str) or not rec[k].strip():
            raise ValueError(f"{path}: {k} must be a non-empty string")
    h = rec.get("headers", [])
    if not isinstance(h, list) or not all(isinstance(x, str) for x in h):
        raise ValueError(f"{path}: headers must be a list of strings")
    out = {k: rec[k].strip() for k in FIELDS}
    out["method"] = out["method"].upper()
    out["credential_class"], out["env"] = out["credential_class"].lower(), out["env"].lower()
    out["headers"] = sorted({x.strip().lower() for x in h if x.strip()})
    return out


def diff(a, b):
    """Return the differing fields as (field, a_value, b_value) tuples."""
    return [(k, a[k], b[k]) for k in (*FIELDS, "headers") if a[k] != b[k]]


def main(argv):
    if len(argv) != 3:
        print(__doc__, file=sys.stderr)
        return 2
    try:
        a, b = load(argv[1]), load(argv[2])
    except ValueError as e:
        print(f"bad input: {e}", file=sys.stderr)
        return 2
    d = diff(a, b)
    for k, x, y in d:
        print(f"differs: {k}: {x} != {y}")
    if not d:
        print("like for like")
    return 1 if d else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
