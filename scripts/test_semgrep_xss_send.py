#!/usr/bin/env python3
"""perun.js.xss: no row for a `send` of an object or array literal, or under a content type a browser cannot run.

Each fixture line marked `// bad` must be reported and every other line must stay clean. All names are fictional. RULES=<dir>
checks another copy of the rules (used to show the healthy cases fail on the old rule). Needs semgrep and prints SKIP without
it (CI sets REQUIRE_SEMGREP=1, which fails instead)."""
# semgrep-live-test
import json, os, shutil, subprocess, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RULES = os.environ.get("RULES") or os.path.join(ROOT, ".claude", "skills", "deep-code-review", "templates", "semgrep-taint")

EXPRESS = r'''
app.get("/1", (req, res) => { res.send(marked.parse(req.query.text)); }); // bad
app.get("/2", (req, res) => { res.send(ejs.render(tpl, { name: req.query.name })); }); // bad
app.get("/3", async (req, res) => { res.send(await renderPage(req.query.q)); }); // bad
app.get("/4", (req, res) => { res.send(views.page(req.query.q)); }); // bad
app.get("/5", (req, res) => { res.send(md.render(req.body.text)); }); // bad
app.get("/6", (req, res) => { const html = await ejs.renderFile("a.ejs", { q: req.query.q }); res.send(html); }); // bad
app.get("/7", (req, res) => { res.send(layout.wrap(`<b>${req.query.q}</b>`)); }); // bad
app.get("/8", (req, res) => { res.send(Mustache.render("<b>{{{q}}}</b>", { q: req.query.q })); }); // bad
app.get("/9", (req, res) => { res.send(ReactDOMServer.renderToString(h(App, { q: req.query.q }))); }); // bad
app.get("/10", (req, res) => { res.send(service.find(req.query.id)); }); // bad
app.get("/11", (req, res) => { res.send(util.format("<b>%s</b>", req.query.q)); }); // bad
app.get("/12", (req, res) => { res.send(handlebars.compile(req.query.tpl)({})); }); // bad
app.get("/13", (req, res) => { const t = _.template("<b><%= q %></b>"); res.send(t({ q: req.query.q })); }); // bad
app.get("/14", (req, res) => { res.send(html.replace("NAME", req.query.name)); }); // bad
app.get("/15", (req, res) => { res.send(this.buildErrorHtml(req.query.msg)); }); // bad
app.get("/16", (req, res) => { res.send(cache.get(req.query.k)); }); // bad
app.get("/5", (req, res) => { res.send(errors.format(req.query.q)); }); // bad
app.get("/6", (req, res) => { res.send(i18n.t("hello", { name: req.query.name })); }); // bad
app.get("/7", (req, res) => { res.send(sprintf("<b>%s</b>", req.query.q)); }); // bad
app.get("/8", async (req, res) => { const b = await fs.promises.readFile(req.query.f, "utf8"); res.send(b); }); // bad
app.get("/9", async (req, res) => { res.send(await translate(req.query.q)); }); // bad
app.get("/10", (req, res) => { res.send(new Error(req.query.q).message); }); // bad
app.get("/11", (req, res) => { res.send(querystring.unescape(req.query.q)); }); // bad
app.get("/12", (req, res) => { res.send(he.decode(req.query.q)); }); // bad
app.get("/13", (req, res) => { res.send(iconv.decode(req.body, "utf8")); }); // bad
app.get("/14", (req, res) => { res.send(JSON.parse(req.query.q).name); }); // bad
app.get("/15", (req, res) => { res.send(_.get(req.query, "q")); }); // bad
app.get("/16", (req, res) => { res.send(lodash.capitalize(req.query.q)); }); // bad
app.get("/17", (req, res) => { res.send(validator.trim(req.query.q)); }); // bad
app.get("/18", (req, res) => { const q = qs.parse(req.url).q; res.send(q); });
app.get("/19", (req, res) => { res.send(url.parse(req.url, true).query.q); });
app.get("/20", (req, res) => { res.send(new URL(req.url, "http://x").searchParams.get("q")); });
app.get("/21", (req, res) => { res.send(req.get("x-name")); });
app.get("/22", (req, res) => { res.send(req.param("q")); });
'''

TYPED = r'''
app.get("/lit", (req, res) => {
  res.send({ name: req.query.name });
  res.send([req.query.name]);
  res.send(JSON.stringify(req.body)); // bad
  res.send(JSON.stringify(req.query)); // bad
  res.send(userService.find(req.query.id)); // bad
  res.send(req.query.q); // bad
});
function json(req, res) {
  res.type("json");
  res.send(JSON.stringify(req.body));
}
function plain(req, res) {
  res.contentType("text/plain");
  res.send(req.query.q);
}
function markdown(req, response) {
  response.set("Content-Type", "text/markdown; charset=utf-8");
  response.send(req.query.q);
}
function office(req, res) {
  res.set({ "Content-Type": "application/vnd.openxmlformats-officedocument.wordprocessingml.document", "X-Acme": "1" });
  res.send(req.query.q);
}
function csv(req, res) {
  res.header("content-type", "text/csv");
  if (req.query.q) {
    res.send(req.query.q);
  }
}
function txt(req, res) {
  res.setHeader("CONTENT-TYPE", "text/plain");
  res.send(req.query.q);
}
function other(req, res) {
  res.setHeader("X-Acme", "text/plain");
  res.send(req.query.q); // bad
}
function html(req, res) {
  res.type("html");
  res.send(req.query.q); // bad
}
function htmlFull(req, res) {
  res.set("Content-Type", "text/html; charset=utf-8");
  res.send(req.query.q); // bad
}
function xhtml(req, res) {
  res.setHeader("Content-Type", "application/xhtml+xml");
  res.send(req.query.q); // bad
}
function svg(req, res) {
  res.contentType("image/svg+xml");
  res.send(req.query.q); // bad
}
function script(req, res) {
  res.header("Content-Type", "text/javascript");
  res.send(req.query.q); // bad
}
function xml(req, res) {
  res.type("xml");
  res.send(req.query.q); // bad
}
function later(req, res) {
  res.send(req.query.q); // bad
  res.type("json");
}
function page(req) {
  document.write(JSON.stringify(req.query)); // bad
}
'''

# A second type, a type set only sometimes, an unknown type: the row stays. An object goes out under a type that was already set.
OTHER_TYPE = r'''
function noType(request, response) {
  response.send(request.query.q); // bad
  socket.send(request.query.q);
}
function twice(req, response) {
  response.type("json");
  response.type("html");
  response.send(req.query.q); // bad
}
function sometimesHtml(req, res) {
  res.type("text/plain");
  if (req.accepts("html")) {
    res.setHeader("Content-Type", "text/html");
  }
  res.send(req.query.q); // bad
}
function htmlInCallback(req, res) {
  res.setHeader("Content-Type", "application/json");
  load((err, page) => {
    res.set({ "X-Acme": "1", "Content-Type": "text/html" });
    res.send(page + req.query.q); // bad
  });
}
function secondInVariable(req, res) {
  res.type("json");
  res.contentType(req.query.kind);
  res.send(req.query.q); // bad
}
function onlyRaw(req, res) {
  req.query.raw && res.type("text/plain");
  res.send(req.query.q); // bad
}
function unknownType(req, res) {
  res.type("text/xsl");
  res.send(req.query.q); // bad
}
function objectAsPage(req, res) {
  res.type("html");
  res.send({ name: req.query.name }); // bad
}
function listSometimesAsPage(req, res) {
  if (req.query.old) res.header("Content-Type", "text/html");
  res.send([req.query.name]); // bad
}
const fromContext = ({ req, res }) => {
  res.type("json");
  res.type("html");
  res.send(req.query.q); // bad
};
function twoHarmless(req, res) {
  res.type("json");
  if (req.query.raw) {
    res.type("text/plain; charset=utf-8");
    res.setHeader("X-Content-Type-Options", "nosniff");
  }
  res.send(req.query.q);
}
function image(req, res) {
  res.set("Content-Type", "image/png");
  res.send(chart(req.query.q));
}
app.get("/short", (req, res) => res.send({ name: req.query.name }));
app.get("/next", asyncHandler(async (req, res) => {
  res.set("Cache-Control", "no-store");
  res.send([req.query.name]);
}));
'''

NEST = r'''
export class AcmeController {
  @Get()
  echo(@Query("q") q: string, @Res() res: Response) {
    res.send(q); // bad
  }

  @Get("m")
  manifest(@Query("q") q: string, @Res() response: Response) {
    response.setHeader("Content-Type", "application/json");
    response.send(q);
  }
}
'''

FILES = {"express.js": EXPRESS, "typed.js": TYPED, "other_type.js": OTHER_TYPE, "nest.ts": NEST}

if not shutil.which("semgrep"):
    if os.environ.get("REQUIRE_SEMGREP") == "1":
        sys.exit("FAIL: REQUIRE_SEMGREP=1 but semgrep is not installed")
    print("SKIP: semgrep not installed")
    sys.exit(0)
with tempfile.TemporaryDirectory() as d:
    for name, body in FILES.items():
        with open(os.path.join(d, name), "w") as f:
            f.write(body)
    run = subprocess.run(["semgrep", "--config", os.path.join(RULES, "js.yml"), "--metrics=off", "--disable-version-check",
                          "--json", "--quiet", "--", *FILES],
                         capture_output=True, text=True, env=dict(os.environ, HOME=d, SEMGREP_USER_HOME=d), cwd=d)
    out = json.loads(run.stdout)
assert not out["errors"], out["errors"]
got = {(x["path"], x["start"]["line"]) for x in out["results"] if x["check_id"].endswith("perun.js.xss")}
want = {(name, i + 1) for name, body in FILES.items() for i, line in enumerate(body.split("\n")) if line.endswith("// bad")}
assert got == want, ("unexpected", sorted(got - want), "missed", sorted(want - got))
print("ok")
