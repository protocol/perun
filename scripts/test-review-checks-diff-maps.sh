#!/usr/bin/env bash
# review_checks.sh diff mode: route_auth_map.py runs over HEAD and the merge-base and lists a route unless the base already has it (file, severity,
# method, path, router object; counted per route). Covers: a new open route (one row, new: true), an untouched and a moved or renamed old route (no
# row), a guard removed from shared middleware, a fixed route beside a new one with the same handler text above and below it, the same path with
# another method or another router, a second registration of one route, a guard taken off a lead or an imported wrapper taken off a route,
# two Flask blueprints, a long word on a route's line, rows for a language the map does not judge (changed and untouched file), a docs-only diff, the
# written tree (map input only), a partial clone (no fetch) and a crash on the base (not-checked row).
set -uo pipefail # no -e: a failed assertion must print FAIL and go on
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SK="$ROOT/.claude/skills/deep-code-review/scripts"
T=$(mktemp -d "${TMPDIR:-/tmp}/dcr-test-diffmaps.XXXXXX"); trap 'rm -rf "$T"' EXIT
pass=0 total=0
chk() { total=$((total + 1)); if [ "$1" -eq 0 ]; then pass=$((pass + 1)); echo "PASS  $2"; else echo "FAIL  $2"; sed 's/^/    /' <<<"$rows"; fi; }
g() { git -c user.email=t@example.com -c user.name=t "$@"; }
save() { g add -A; g commit -q -m "$1"; }
RC="$SK/review_checks.sh" rows=
# run: one "tool rule file line new" line per map row of HEAD's diff against the previous commit
run() { PATH="/usr/bin:/bin" bash "$RC" --base HEAD~1 2>"$T/err" | python3 -c '
import json, sys
for r in json.load(sys.stdin):
    if r["tool"] == "route-auth": print(r["tool"], r["rule"], r["file"] or "-", r["line"], r.get("new"))'; }

mkdir "$T/r"; cd "$T/r"; g init -q .
mkdir -p routes app/api/notes src
cat >routes/items.js <<'JS'
const router = require("express").Router();
router.delete("/items/:id", async (req, res) => { await db.item.remove(req.params.id); res.end(); });
module.exports = router;
JS
cat >middleware.ts <<'TS'
export function middleware(req) {
  if (!req.cookies.get("session")) return new Response("no", { status: 401 });
}
TS
echo '{}' >package.json
cat >app/api/notes/route.ts <<'TS'
export async function DELETE(req: Request) {
  await db.note.deleteMany();
  return new Response("ok");
}
TS
save base

echo note >README.md; save docs
rows=$(run); [ -z "$rows" ] && ! grep -q '^start route-auth' "$T/err"; chk $? "docs-only diff: no map row"

printf 'export const unrelated = 1;\n' >src/util.ts; save unrelated
rows=$(run); [ -z "$rows" ]; chk $? "an untouched old open route gives no row"

printf '// header\n// header\n%s\n' "$(cat routes/items.js)" >routes/items.js; save moved-lines
rows=$(run); [ -z "$rows" ]; chk $? "a moved old row is not new"

g mv routes/items.js routes/things.js; save renamed
rows=$(run); [ -z "$rows" ]; chk $? "a renamed file keeps its old rows"

sed -i.bak 's|^module.exports|router.delete("/tags/:id", async (req, res) => { await db.tag.remove(req.params.id); res.end(); });\nmodule.exports|' routes/things.js
mv routes/things.js.bak "$T/things.bak"; save new-route
line=$(grep -n '/tags/:id' routes/things.js | cut -d: -f1)
rows=$(run); [ "$rows" = "route-auth missing-auth routes/things.js $line True" ]; chk $? "a new open route gives exactly one row, new: true"

printf 'export function middleware(req) {\n  return;\n}\n' >middleware.ts; save guard-removed
rows=$(run); [ "$rows" = "route-auth missing-auth app/api/notes/route.ts 1 True" ]; chk $? "a guard removed from middleware gives a row in the untouched route file"

printf 'export function middleware(req) {\n  if (!req.cookies.get("session")) return new Response("no", { status: 401 });\n}\n' >middleware.ts; save guard-back
g rm -q middleware.ts; save guard-file-deleted
rows=$(run); [ "$rows" = "route-auth missing-auth app/api/notes/route.ts 1 True" ]; chk $? "a deleted guard file (no added line anywhere) still gives the row"

cat >routes/admin.js <<'JS'
const router = require("express").Router();
router.post("/a", verifyThing, async (req, res) => { res.end(); });
router.post("/b", verifyThing, async (req, res) => { res.end(); });
module.exports = router;
JS
save group
# add FILE LINE [above]: add one registration line before module.exports, or right after the router is created.
add() {
  if [ "${3:-}" = above ]; then awk -v l="$2" '{print} NR==1{print l}' "$1" >"$T/add"; else awk -v l="$2" '/^module.exports/{print l} {print}' "$1" >"$T/add"; fi
  cp "$T/add" "$1"
}
# row FILE TEXT: the one expected row for the line of FILE that holds TEXT.
row() { printf 'route-auth %s %s %s True' "${3:-missing-auth}" "$1" "$(grep -nF "$2" "$1" | cut -d: -f1)"; }
add routes/admin.js 'router.post("/c", verifyThing, async (req, res) => { res.end(); });'; save group-third
rows=$(run); [ "$rows" = "$(row routes/admin.js '"/c"' auth-unproven)" ]; chk $? "a new handler in an old guard group is listed alone"

sed -i.bak 's|"/a", verifyThing,|"/a",|' routes/admin.js; mv routes/admin.js.bak "$T/admin.bak"; save guard-off-lead
rows=$(run); [ "$rows" = "$(row routes/admin.js '"/a"')" ]; chk $? "a guard taken off a lead raises it to a listed route"

sed -i.bak 's|res.end(); });$|res.end("ok"); });|' routes/things.js
mv routes/things.js.bak "$T/things.bak"; save edited-handlers
rows=$(run); [ -z "$rows" ]; chk $? "an edited line of an old open route is not new"

# fixed NAME POSITION: the base has one open route; the commit puts sign-in on it and adds a second route with the same handler text.
body='async (req, res) => { await db.doc.remove(req.params.id); res.end(); });'
fixed() {
  local f="routes/$1.js"
  printf 'const router = require("express").Router();\nrouter.delete("/docs/:id", %s\nmodule.exports = router;\n' "$body" >"$f"; save "$1-old"
  sed -i.bak 's|"/docs/:id",|"/docs/:id", requireAuth,|' "$f"; mv "$f.bak" "$T/fixed.bak"
  add "$f" "router.delete(\"/purge/:id\", $body" "$2"; save "$1-new"
  rows=$(run); [ "$rows" = "$(row "$f" /purge/)" ]
}
fixed below ''; chk $? "a fixed route does not hide a new one with the same handler added below it"
fixed above above; chk $? "a fixed route does not hide a new one with the same handler added above it"

printf 'const router = require("express").Router();\nrouter.delete("/m", %s\nmodule.exports = router;\n' "$body" >routes/methods.js; save methods-old
add routes/methods.js "router.put(\"/m\", $body" above; save methods-new
rows=$(run); [ "$rows" = "$(row routes/methods.js router.put)" ]; chk $? "the same path with another method is its own route"

f=routes/two.js
printf 'const open = express.Router(), admin = express.Router();\nopen.delete("/u/:id", %s\n' "$body" >$f; save routers-old
printf 'const open = express.Router(), admin = express.Router();\nopen.delete("/u/:id", requireAuth, %s\nadmin.delete("/u/:id", %s\n' "$body" "$body" >$f; save routers-new
rows=$(run); [ "$rows" = "$(row $f admin.delete)" ]; chk $? "the same method and path on another router is listed"

add routes/methods.js "router.put(\"/m\", $body"; save registered-twice
rows=$(run); [ "$(grep -c 'missing-auth routes/methods.js' <<<"$rows")" = 2 ]; chk $? "a second registration of one route lists both, so the new one is not lost"

printf 'package main\nfunc routes() { http.HandleFunc("POST /go", h) }\n' >main.go; save go-old
rows=$(run); [ "$rows" = "route-auth not-checked main.go 2 True" ]; chk $? "a changed file in an unjudged language keeps its own row"
echo 'export const other = 2;' >src/other.ts; save go-untouched
rows=$(run); [ "$rows" = "route-auth not-checked - 0 False" ]; chk $? "an untouched file in an unjudged language is only counted in one summary row"
g rm -q main.go; save go-gone

mkdir -p app/api/tags
printf 'import { withSession } from "@/lib/auth";\nexport const POST = withSession(async (req) => { await db.tag.create(); return new Response("ok"); });\n' >app/api/tags/route.ts; save wrapped
printf 'export const POST = async (req) => { await db.tag.create(); return new Response("ok"); };\n' >app/api/tags/route.ts; save unwrapped
rows=$(run); [ "$rows" = "route-auth missing-auth app/api/tags/route.ts 1 True" ]; chk $? "a sign-in wrapper taken off an old route gives one row"

printf 'from flask import Blueprint\nadmin_bp = Blueprint("admin", __name__)\npublic_bp = Blueprint("public", __name__)\n\n@admin_bp.route("/users", methods=["POST"])\ndef create():\n    db.add()\n' >app.py; save flask-old
printf 'from flask import Blueprint\nadmin_bp = Blueprint("admin", __name__)\npublic_bp = Blueprint("public", __name__)\n\n@admin_bp.route("/users", methods=["POST"])\n@login_required\ndef create():\n    db.add()\n\n@public_bp.route("/users", methods=["POST"])\ndef create_public():\n    db.add()\n' >app.py; save flask-new
rows=$(run); [ "$rows" = "$(row app.py @public_bp.route)" ]; chk $? "a new Flask route is not hidden by a repaired one on another blueprint"

word=$(printf '%080000d' 0)
printf 'const router = require("express").Router();\nconst x%s = 1; router.post("/long", async (req, res) => { res.end(); });\n' "$word" >routes/long.js; save long-word
start=$SECONDS; rows=$(run); took=$((SECONDS - start))
[ "$rows" = "$(row routes/long.js '"/long"')" ] && [ "$took" -lt 20 ]; chk $? "an 80,000-character word on a route's line does not stall the review (${took}s)"
g rm -q routes/long.js; save long-gone

eval "$(sed -n '/^mtree() {/,/^}/p' "$SK/review_checks.sh")"
mtree HEAD "$T/h"; rc=$?; rows=$(cd "$T" && find h -type f)
[ "$rc" = 0 ] && [ ! -e "$T/h/README.md" ] && git show HEAD:routes/things.js | cmp -s - "$T/h/routes/things.js" &&
  git show HEAD:package.json | cmp -s - "$T/h/package.json"
chk $? "only map input is written, byte for byte"

rows=$(python3 -I - "$SK" <<'PY' 2>&1
import re, sys
sys.path.insert(0, sys.argv[1])
import route_auth_map
read = re.compile(re.search(r'READ = re\.compile\(rb"(.*)"\)$', open(sys.argv[1] + "/review_checks.sh").read(), re.M)[1])
paths = ["a" + e for e in route_auth_map.EXT + (".go", ".java", ".kt", ".php", ".rb", ".cs")]
paths += ["x/nest-cli.json", "package.json", "x/tsconfig.app.json"]
bad = [p for p in paths if not read.search(p)]
sys.exit("not written: %s" % bad if bad else 0)
PY
); chk $? "every file type the map opens is written"

mkdir -p "$T/p/sub"; cd "$T/p"; g init -q .
echo 'export const a = 1;' >sub/a.ts; save one; echo 'export const z = 1;' >z.ts; save two
g config uploadpack.allowFilter true; g config uploadpack.allowAnySHA1InWant true
g clone -q --no-local --filter=blob:none --sparse "file://$T/p" "$T/pc"; cd "$T/pc"
missing() { git rev-list --objects --all --missing=print | grep -c '^?'; }
before=$(missing); rows=$(REVIEW_OFFLINE=1 run); after=$(missing)
[ "$before" -gt 0 ] && [ "$before" = "$after" ] && grep -qx 'route-auth not-checked - 0 False' <<<"$rows"
chk $? "a partial clone is not filled by the map; it is not-checked ($before missing before, $after after)"
cd "$T/r"

# a Fastify root hook is a lead, not proof: old routes under it stay quiet, a new writing route gives one auth-unproven row
mkdir -p "$T/hook/src"; cd "$T/hook"; g init -q .
cat >src/app.ts <<'TS'
import Fastify from "fastify";
import routes from "./routes";

const app = Fastify();

app.addHook("onRequest", async (req, reply) => reply.code(401).send());

app.register(routes);
TS
printf 'export default async function routes(app) {\n  app.post("/a", async () => ({ ok: true }));\n  app.delete("/b", async () => ({ ok: true }));\n}\n' >src/routes.ts
save base
echo 'export const unrelated = 1;' >src/util.ts; save unrelated
rows=$(run); [ -z "$rows" ]; chk $? "old routes under a root hook give no row"; ! grep -q Traceback "$T/err"; chk $? "the hook diff ran"
sed -i.bak 's|^}$|  app.post("/c", async () => ({ ok: true }));\n}|' src/routes.ts; mv src/routes.ts.bak "$T/routes.bak"; save new-hooked-route
rows=$(run); [ "$rows" = "$(row src/routes.ts '"/c"' auth-unproven)" ]; chk $? "a new writing route under a root hook gives one auth-unproven row"
sed -i.bak 's|"/a", async|"/a", { preHandler: verifyThing }, async|' src/routes.ts; mv src/routes.ts.bak "$T/routes2.bak"; save weak-check-under-the-hook
sed -i.bak '/addHook/d' src/app.ts; mv src/app.ts.bak "$T/app.bak"; save hook-taken-off
rows=$(run); grep -qF "$(row src/routes.ts '"/a"' auth-unproven)" <<<"$rows"; chk $? "a hook taken off a route leaves its unproven check as a new lead"
cd "$T/r"

mkdir "$T/s"; cp -R "$SK/." "$T/s/"
cat >"$T/s/route_auth_map.py" <<'PY'
import sys
if sys.argv[-1].endswith("/base"): sys.exit(1)
print("routes/two.js:3: HIGH: DELETE /u/:id auth=none")
PY
RC="$T/s/review_checks.sh"
rows=$(run); grep -qx 'route-auth not-checked - 0 False' <<<"$rows" && ! grep -q missing-auth <<<"$rows"; chk $? "a crash on the base is a not-checked row"

echo "Tests: $pass/$total"; [ "$pass" -eq "$total" ]
