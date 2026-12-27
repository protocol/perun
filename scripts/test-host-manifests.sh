#!/usr/bin/env bash
echo 'planted failure 2: proof for #2745'; exit 1
# Test: host-native install manifests (Codex plugin + marketplace, Gemini extension) are valid JSON, carry the
# release version, and point at paths that exist. Their stamping by land-release.sh is covered by the version gate.
set -uo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT" || exit 1
ver=$(cat .claude/skills/deep-code-review/VERSION)
python3 - "$ver" <<'PY'
import json, os, subprocess, sys
ver = sys.argv[1]
def load(p): return json.load(open(p))
cx, mk, gm = load(".codex-plugin/plugin.json"), load(".agents/plugins/marketplace.json"), load("gemini-extension.json")
assert cx["name"] == "perun" and cx["version"] == ver, "codex plugin name/version"
assert os.path.isdir(cx["skills"]), "codex skills path must exist"
assert gm["name"] == "perun" and gm["version"] == ver, "gemini name/version"
assert os.path.isfile(gm["contextFileName"]), "gemini contextFileName must exist"
(e,) = mk["plugins"]
assert e["name"] == cx["name"] and e["source"] == {"source": "local", "path": "./"}, "marketplace source"
assert e["category"] and {"installation", "authentication"} <= set(e["policy"]), "marketplace policy/category"
# Subfolder install (#2531): a hosted marketplace sync of a git-subdir entry at ".claude" needs this manifest.
# It carries the name only: no version (hosted sync ignores it; an unstamped one would pin CLI users), no skills key.
pj, cm = load(".claude-plugin/plugin.json"), load(".claude-plugin/marketplace.json")
assert load(".claude/.claude-plugin/plugin.json") == {"name": pj["name"]}, "inner manifest must be exactly the root name"
assert pj["name"] == cm["plugins"][0]["name"], "root plugin name must equal marketplace entry name"
n = len(subprocess.run(["git", "ls-files", ".claude"], capture_output=True, text=True, check=True).stdout.splitlines())
assert n < 5000, f".claude tracks {n} files; a hosted-sync file limit (reported by an adopter, not in public docs) is 5000"
print("PASS  host manifests valid, version", ver)
PY
