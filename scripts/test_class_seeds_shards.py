#!/usr/bin/env python3
"""The class seeds split across CI legs without losing a case, and ci.yml runs each heavy real-hub step in one leg.

SHARD=i/n slices the hub cases (one serial chain) and the other cases (threads) separately, so no leg gets all the slow
ones. A malformed SHARD exits non-zero naming the value, before any seed runs. Needs no scanner."""
import glob
import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import test_class_seeds as seeds  # noqa: E402

cases = seeds.CASES + [x for f in sorted(glob.glob(os.path.join(seeds.SEEDS, "cases.d", "*.json"))) for x in json.load(open(f))]
key = lambda cs: [json.dumps(c, sort_keys=True) for c in cs]
hub = lambda cs: sum(c["tool"].startswith("hub:") for c in cs)

assert seeds.shard(cases, None) == cases, "unset SHARD must run every case"
legs = [seeds.shard(cases, f"{i}/2") for i in (1, 2)]
assert not set(key(legs[0])) & set(key(legs[1])), "a case is in both shards"
assert sorted(key(legs[0]) + key(legs[1])) == sorted(key(cases)), "the shards do not add up to the case list"
assert abs(hub(legs[0]) - hub(legs[1])) <= 1, "hub cases are not split evenly"
assert abs((len(legs[0]) - hub(legs[0])) - (len(legs[1]) - hub(legs[1]))) <= 1, "other cases are not split evenly"

for bad in ("", "0/2", "3/2", "a/b", "1/0"):
    r = subprocess.run([sys.executable, "-I", str(ROOT / "scripts" / "test_class_seeds.py")], capture_output=True, text=True,
                       timeout=60, env=dict(os.environ, SHARD=bad))
    assert r.returncode != 0 and f"bad SHARD {bad!r}" in r.stderr, (bad, r.returncode, r.stdout[-300:], r.stderr[-300:])

ci = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
job = re.search(r"^  real-hub:\n(.*?)(?=^  [\w-]+:\n)", ci, re.M | re.S).group(1)
assert re.search(r"^      fail-fast: false$", job, re.M) and re.search(r"^        leg: \[a, b, c\]$", job, re.M), "three legs, fail-fast off"
steps = re.split(r"^      - ", job, flags=re.M)


def step(command):
    """The one real-hub step whose text runs `command`."""
    found = [s for s in steps if command in s]
    assert len(found) == 1, (command, len(found))
    return found[0]


for command, cond in (("bash scripts/semgrep-live-tests.sh", "matrix.leg == 'a'"),
                      ("python3 -I scripts/test_class_seeds.py", "matrix.leg != 'c'"),
                      ("bash scripts/test-review-checks-real-hub.sh", "matrix.leg == 'c'"),
                      ("python3 scripts/bench_tool_only.py", "matrix.leg == 'c'")):
    assert f"\n        if: {cond}\n" in step(command), (command, "must run only if", cond)
assert "SHARD: ${{ matrix.leg == 'a' && '1/2' || '2/2' }}" in step("scripts/test_class_seeds.py"), "seed legs a and b must take 1/2 and 2/2"
needs = re.search(r"^  gates:\n    needs: \[(.*)\]$", ci, re.M).group(1)
assert "real-hub" in needs.split(", "), "gates must need real-hub"
print(f"class-seeds-shards: OK ({len(cases)} cases, {len(legs[0])} + {len(legs[1])})")
