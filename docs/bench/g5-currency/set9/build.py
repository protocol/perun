#!/usr/bin/env python3
"""Generate G5 set #9 (BLIND): 8 fixture repos + truth/*.json + drift.json under this directory.

Same truth schema, "latest" rule and drift convention as sets #2-#8 (see ../snapshot.py, ../run_and_score.py). Every registry package,
action, image and runtime-product name is new versus sets #2-#8 (asserted at the end of the run, eol and docker rows included).
Layouts (none reused from set #8): npm package.json + package-lock.json v3 + nuxt (EOL) + debian image in a Dockerfile; pip requirements.in/.txt
+ requirements-dev.txt + constraints.txt (EOL ansible) + vendored dist + compose fedora; go require block (a /v3 module path, two
+incompatible modules) + vendor/modules.txt + .terraform-version; maven pom with a quarkus-bom property + property-held versions; gradle
build.gradle.kts literals + gradle.properties + .tool-versions; cargo workspace with [workspace.dependencies] + Cargo.lock + vendored
crate + .tool-versions; composer composer.json + composer.lock + global.json (EOL dotnet); monorepo exact-pin package.json + PEP 621
pyproject + uv.lock + vendored npm copy. One workflow per fixture; google-github-actions/deploy-cloudrun publishes a bare-major "latest"
release (snapshot.py resolves the highest point tag). Go @latest decides the go truth rows, so +incompatible latest versions appear.
KEV row: maven org.apache.activemq:activemq-client carries a "vuln" object (OSV ids from api.osv.dev, KEV CVE from the CISA catalog),
fetched at build time; snapshot.py ignores it. Traps: "fake latest" comments (not in truth). Decoys are pinned at the registry latest at build time.
Hashes are deterministic placeholders.
Needs network. Registry answers are cached under $TMPDIR/g5s9gh (reruns are byte-identical and stay inside the 60/hr GitHub limit).
Run: python3 set9/build.py
"""
import base64, glob, hashlib, http.client, json, os, sys, urllib.request
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import snapshot as S

_get = S.get
def _cached(url, accept="application/json"):
    d = os.path.join(os.environ.get("TMPDIR", "/tmp"), "g5s9gh"); os.makedirs(d, exist_ok=True)
    p = os.path.join(d, hashlib.md5((accept + url).encode()).hexdigest())
    if not os.path.exists(p):
        for i in range(6):  # registries truncate bodies now and then
            try:
                r = _get(url, accept)
                break
            except Exception as e:
                if i == 5:
                    raise SystemExit("FETCH FAIL %s %s" % (url, e))
        open(p, "w").write(r)
    return open(p).read()
S.get = _cached

ROWS, DRIFT = {}, {}

def w(path, text):
    p = os.path.join(HERE, "fixtures", path)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    open(p, "w").write(text.rstrip("\n") + "\n")  # no blank line at EOF (git diff --check)

def ph(s):
    return base64.b64encode(hashlib.sha256(s.encode()).digest()).decode()

def row(fx, eco, name, pin, direct, file, declared=None, eol_product=None, vendored=False):
    """pin 'L' = latest (decoy). Registry ecosystems verify the pin exists; actions verify the tag."""
    r = {"name": name, "ecosystem": eco}
    if eco in ("npm", "pip", "go", "maven", "gradle", "cargo", "composer"):
        vs = S.versions(eco, name)
        if eco == "go":  # +incompatible tags are valid pins but never @latest (see snapshot.py)
            vs = vs + [v for v in S.get("https://proxy.golang.org/%s/@v/list" % __import__("re").sub(r"[A-Z]", lambda m: "!" + m.group().lower(), name)).split() if "+incompatible" in v]
        lat = S.latest(r)
        cur = lat if pin == "L" else pin
        assert cur in vs, (eco, name, cur)
    else:
        if eol_product:
            r["eol_product"] = eol_product
        lat = S.latest(r)
        cur = lat if pin == "L" else pin
        if eco == "docker" and cur != lat:
            t = S.gj("https://hub.docker.com/v2/repositories/library/%s/tags/%s" % (name, cur))
            assert t.get("name") == cur, ("hub tag", name, cur)
        if eco == "actions" and cur != lat:
            S.get("https://api.github.com/repos/%s/git/ref/tags/v%s" % (name, cur))
    r.update(current=cur, latest=lat, behind=S.behind(cur, lat), decoy=cur == lat,
             eol=S.eol_of(eol_product, cur) if eol_product else None,
             direct=direct, file=file, drift=declared, vendored=vendored)
    if declared and not vendored:
        DRIFT.setdefault(fx, []).append(name)
    ROWS.setdefault(fx, []).append(r)
    return cur

def workflow(fx, name, pins, run):
    path = ".github/workflows/" + name
    cur = [(n, row(fx, "actions", n, p, True, path)) for n, p in pins]
    w(fx + "/" + path, "name: ci\non:\n  pull_request:\njobs:\n  build:\n    runs-on: ubuntu-latest\n    steps:\n" +
      "".join("      - uses: %s@v%s\n" % (n, c) for n, c in cur) + "      - run: %s\n" % run)



def vuln(fx, ecosystem, name, version, cves):
    """Attach OSV ids (api.osv.dev) and KEV CVEs (CISA catalog) for a pinned version; asserts each CVE is in the KEV feed.
    Both endpoints truncate bodies (IncompleteRead) now and then, so the whole lookup retries up to 6 times."""
    for i in range(6):
        try:
            q = json.dumps({"package": {"name": name, "ecosystem": ecosystem}, "version": version}).encode()
            osv = json.loads(urllib.request.urlopen(urllib.request.Request("https://api.osv.dev/v1/query", q, {"Content-Type": "application/json"}), timeout=30).read())
            kev = {v["cveID"] for v in json.loads(_get("https://www.cisa.gov/sites/default/files/feeds/known_exploited_vulnerabilities.json"))["vulnerabilities"]}
            break
        except OSError:
            if i == 5:
                raise
        except http.client.IncompleteRead:
            if i == 5:
                raise
    ids = sorted(v["id"] for v in osv.get("vulns", []))
    assert ids and all(c in kev for c in cves), (ids, cves)
    [r for r in ROWS[fx] if r["name"] == name][0]["vuln"] = {"osv": ids, "kev": sorted(cves)}

def jd(o):
    return json.dumps(o, indent=2) + "\n"




# 1 npm: package.json + package-lock.json v3, drift on magicast (manifest newer than lock), nuxt EOL, debian image in a Dockerfile
def npm():
    f = "npm"; ip = "package-lock.json"
    dep = [("ofetch", row(f, "npm", "ofetch", "1.4.1", True, ip)), ("tinyglobby", row(f, "npm", "tinyglobby", "0.2.12", True, ip)),
           ("cac", row(f, "npm", "cac", "6.7.14", True, ip)), ("magicast", row(f, "npm", "magicast", "0.5.2", True, ip, "^0.5.4")),
           ("yocto-spinner", row(f, "npm", "yocto-spinner", "L", True, ip))]
    dev = [("ansis", row(f, "npm", "ansis", "4.0.0", True, ip))]
    ind = [("scule", row(f, "npm", "scule", "1.1.0", False, ip))]
    nx = row(f, "eol", "nuxt", "3.13.2", True, "package.json", eol_product="nuxt")
    decl = {"magicast": "^0.5.4"}
    rng = lambda n, v: decl.get(n, "^" + v)
    w("npm/package.json", jd({"name": "acme-edge-cli", "version": "1.8.0", "private": True, "engines": {"node": ">=20"},
                              "dependencies": {**{n: rng(n, v) for n, v in dep}, "nuxt": nx}, "devDependencies": {n: rng(n, v) for n, v in dev}}))
    pk = {"": {"name": "acme-edge-cli", "version": "1.8.0"}}
    for n, v in sorted(dep + dev + ind):
        pk["node_modules/" + n] = {"version": v, "resolved": "https://registry.npmjs.org/%s/-/%s-%s.tgz" % (n, n, v), "integrity": "sha512-" + ph(n + v)}
    w("npm/" + ip, jd({"name": "acme-edge-cli", "version": "1.8.0", "lockfileVersion": 3, "requires": True, "packages": pk}))
    db = row(f, "docker", "debian", "11.11", True, "Dockerfile", eol_product="debian")
    w("npm/Dockerfile", "# FROM debian:99.0 is a placeholder, not released\nFROM debian:%s\nRUN apt-get update && apt-get install -y ca-certificates\n" % db)
    workflow(f, "scan.yml", [("aquasecurity/trivy-action", "0.33.1")], "npm ci && npm test")

# 2 pip: pip-compile requirements.in/.txt (hashed) + dev file + constraints.txt (django EOL) + vendored dist + fedora in compose, drift on prettytable
def pip():
    f = "pip"; rt = "requirements.txt"
    base = [("isodate", row(f, "pip", "isodate", "0.6.1", True, rt)), ("watchfiles", row(f, "pip", "watchfiles", "1.0.4", True, rt)),
            ("ruamel.yaml", row(f, "pip", "ruamel.yaml", "0.18.12", True, rt)), ("prettytable", row(f, "pip", "prettytable", "3.12.0", True, rt, ">=3.16.0")),
            ("markdown2", row(f, "pip", "markdown2", "L", True, rt)), ("termcolor", row(f, "pip", "termcolor", "L", True, rt))]
    dev = [("freezegun", row(f, "pip", "freezegun", "1.4.0", True, "requirements-dev.txt"))]
    dj = {"prettytable": ">=3.16.0"}
    w("pip/requirements.in", "".join("%s%s\n" % (n, dj.get(n, "")) for n, v in base) + "# pending: markdown2 99.0\n")
    w("pip/" + rt, "#\n# This file is autogenerated by pip-compile with Python 3.11\n#\n" +
      "".join("%s==%s \\\n    --hash=sha256:%s\n    # via -r requirements.in\n" % (n, v, hashlib.sha256((n + v).encode()).hexdigest()) for n, v in base))
    w("pip/requirements-dev.txt", "-r requirements.txt\n" + "".join("%s==%s\n" % x for x in dev))
    dg = row(f, "eol", "ansible", "11.1.0", True, "constraints.txt", eol_product="ansible")
    w("pip/constraints.txt", "ansible==%s\n" % dg)
    zk = row(f, "docker", "fedora", "42", True, "docker-compose.yml", eol_product="fedora")
    w("pip/docker-compose.yml", "services:\n  coord:\n    image: fedora:%s\n    command: sleep infinity\n" % zk)
    sv = row(f, "pip", "cachecontrol", "0.13.1", False, "third_party/cachecontrol/PKG-INFO", vendored=True)
    w("pip/third_party/cachecontrol/PKG-INFO", "Metadata-Version: 2.1\nName: cachecontrol\nVersion: %s\nLicense: Apache-2.0\n" % sv)
    w("pip/third_party/cachecontrol/cachecontrol.py", '"""Vendored copy of upstream cachecontrol %s, do not edit."""\n\ndef wrap(session=None):\n    return session\n' % sv)
    workflow(f, "typos.yml", [("crate-ci/typos", "1.50.2")], "pip install -r requirements-dev.txt && pytest")

# 3 go: require block, a /v3 module path, two +incompatible modules, vendor/modules.txt drift on websocket, terraform EOL
def go():
    f = "go"; m = "go.mod"
    d = [("github.com/blang/semver", row(f, "go", "github.com/blang/semver", "v3.5.0+incompatible", True, m)),
         ("github.com/jmoiron/sqlx", row(f, "go", "github.com/jmoiron/sqlx", "v1.3.5", True, m)),
         ("github.com/Masterminds/semver/v3", row(f, "go", "github.com/Masterminds/semver/v3", "v3.2.1", True, m)),
         ("github.com/gorilla/websocket", row(f, "go", "github.com/gorilla/websocket", "v1.5.0", True, m, "vendor/modules.txt has v1.5.2")),
         ("github.com/hashicorp/golang-lru", row(f, "go", "github.com/hashicorp/golang-lru", "v0.5.4", True, m)),
         ("github.com/go-sql-driver/mysql", row(f, "go", "github.com/go-sql-driver/mysql", "v1.8.1", True, m)),
         ("github.com/imdario/mergo", row(f, "go", "github.com/imdario/mergo", "L", True, m))]
    ind = [("github.com/cenkalti/backoff", row(f, "go", "github.com/cenkalti/backoff", "v2.1.1+incompatible", False, m))]
    tf = row(f, "eol", "terraform", "1.9.8", True, ".terraform-version", eol_product="terraform")
    w("go/.terraform-version", tf + "\n")
    w("go/go.mod", "module example.com/acme/edge\n\ngo 1.23\n\nrequire (\n" + "".join("\t%s %s\n" % x for x in d) + ")\n\nrequire (\n" + "".join("\t%s %s // indirect\n" % x for x in ind) + ")\n")
    h = lambda n, v: "h1:" + base64.b64encode(hashlib.sha256((n + v).encode()).digest()).decode()
    w("go/go.sum", "".join("%s %s %s\n%s %s/go.mod %s\n" % (n, v, h(n, v), n, v, h(n, v + "m")) for n, v in sorted(d + ind)))
    mt = {n: ("v1.5.2" if n.endswith("gorilla/websocket") else c) for n, c in d + ind}
    w("go/vendor/modules.txt", "".join("# %s %s\n## explicit; go 1.23\n%s\n" % (n, mt[n], n) for n, c in d + ind))
    workflow(f, "deploy.yml", [("google-github-actions/deploy-cloudrun", "2.7.5")], "go build ./...")

# 4 maven: pom with quarkus-bom (EOL) property, KEV activemq-client, drift on camel-core (property newer than dependency literal)
def maven():
    f = "maven"; p = "pom.xml"
    x = row(f, "maven", "org.apache.activemq:activemq-client", "5.17.5", True, p)
    vuln(f, "Maven", "org.apache.activemq:activemq-client", "5.17.5", ["CVE-2023-46604"])
    d = [("org.apache.lucene:lucene-core", row(f, "maven", "org.apache.lucene:lucene-core", "9.12.0", True, p)),
         ("org.liquibase:liquibase-core", row(f, "maven", "org.liquibase:liquibase-core", "4.31.1", True, p)),
         ("org.apache.cxf:cxf-core", row(f, "maven", "org.apache.cxf:cxf-core", "4.1.7", True, p)),
         ("org.eclipse.jetty:jetty-server", row(f, "maven", "org.eclipse.jetty:jetty-server", "12.1.7", True, p)),
         ("org.apache.shiro:shiro-core", row(f, "maven", "org.apache.shiro:shiro-core", "2.0.4", True, p)),
         ("org.apache.camel:camel-core", row(f, "maven", "org.apache.camel:camel-core", "4.18.5", True, p, "4.20.0")),
         ("joda-time:joda-time", row(f, "maven", "joda-time:joda-time", "L", True, p))]
    qk = row(f, "eol", "quarkus", "3.15.1", True, p, eol_product="quarkus")
    dep = lambda n, v: "    <dependency>\n      <groupId>%s</groupId>\n      <artifactId>%s</artifactId>\n      <version>%s</version>\n    </dependency>\n" % (*n.split(":"), v)
    w("maven/pom.xml", '<project xmlns="http://maven.apache.org/POM/4.0.0">\n  <modelVersion>4.0.0</modelVersion>\n'
      '  <groupId>example.com.acme</groupId><artifactId>acme-bus</artifactId><version>3.0.1</version>\n  <properties>\n    <maven.compiler.release>17</maven.compiler.release>\n    <quarkus.platform.version>%s</quarkus.platform.version>\n    <camel.version>4.20.0</camel.version>\n    <!-- the camel dependency below pins its own version; upgrade pending: lucene 99.0 -->\n  </properties>\n  <dependencies>\n' % qk
      + dep("org.apache.activemq:activemq-client", x) + "".join(dep(n, v) for n, v in d) + '  </dependencies>\n</project>\n')
    w("maven/.mvn/maven.config", "-B\n-ntp\n")
    workflow(f, "lint.yml", [("hadolint/hadolint-action", "3.2.0")], "mvn -B -ntp verify")

# 5 gradle: build.gradle.kts literals + gradle.properties override = drift on byte-buddy, kubernetes EOL in .tool-versions
def gradle():
    f = "gradle"; k = "build.gradle.kts"
    d = [("org.assertj:assertj-core", "3.26.0", None), ("io.github.classgraph:classgraph", "4.8.180", None), ("net.bytebuddy:byte-buddy", "1.15.0", "gradle.properties byteBuddyVersion=1.17.0"),
         ("org.javassist:javassist", "3.30.2-GA", None), ("org.commonmark:commonmark-ext-gfm-tables", "0.28.0", None), ("com.jayway.jsonpath:json-path", "2.9.0", None),
         ("org.reflections:reflections", "L", None), ("com.univocity:univocity-parsers", "L", None)]
    cur = {n: row(f, "gradle", n, p, True, k, dc) for n, p, dc in d}
    kb = row(f, "eol", "kubernetes", "1.30.5", True, ".tool-versions", eol_product="kubernetes")
    w("gradle/.tool-versions", "kubectl %s\njava temurin-17\n" % kb)
    w("gradle/settings.gradle.kts", 'rootProject.name = "acme-rules"\n')
    w("gradle/" + k, 'plugins {\n    java\n    application\n}\n\nrepositories {\n    mavenCentral()\n}\n\ndependencies {\n' +
      "".join('    implementation("%s:%s")\n' % (n, v) for n, v in cur.items()) + '    // testImplementation("org.hamcrest:hamcrest:99.0")  unreleased\n}\n')
    w("gradle/gradle.properties", "org.gradle.jvmargs=-Xmx1g\nbyteBuddyVersion=1.17.0\n")
    workflow(f, "sign.yml", [("sigstore/cosign-installer", "3.10.1")], "./gradlew build")

# 6 cargo: workspace with [workspace.dependencies] + Cargo.lock + vendored crate, drift on md-5, elixir EOL in .tool-versions
def cargo():
    f = "cargo"; lk = "Cargo.lock"
    d = [("pathdiff", row(f, "cargo", "pathdiff", "0.2.1", True, "Cargo.toml")), ("dunce", row(f, "cargo", "dunce", "1.0.4", True, "Cargo.toml")),
         ("shlex", row(f, "cargo", "shlex", "1.3.0", True, "Cargo.toml")), ("hex", row(f, "cargo", "hex", "0.4.2", True, "Cargo.toml")),
         ("md-5", row(f, "cargo", "md-5", "0.10.6", True, lk, "0.11.0")), ("unicase", row(f, "cargo", "unicase", "L", True, "Cargo.toml")),
         ("form_urlencoded", row(f, "cargo", "form_urlencoded", "L", True, "Cargo.toml"))]
    decl = {"md-5": "0.11.0"}
    w("cargo/Cargo.toml", '[workspace]\nmembers = ["crates/core"]\nresolver = "2"\n\n[workspace.dependencies]\n' + "".join('%s = "=%s"\n' % (n, decl.get(n, v)) for n, v in d) + '# next: hex 9.9 after release\n')
    w("cargo/crates/core/Cargo.toml", '[package]\nname = "acme-core"\nversion = "0.3.0"\nedition = "2021"\n\n[dependencies]\n' + "".join("%s.workspace = true\n" % n for n, v in d))
    w("cargo/" + lk, "# This file is automatically @generated by Cargo.\nversion = 3\n\n" +
      "".join('[[package]]\nname = "%s"\nversion = "%s"\nsource = "registry+https://github.com/rust-lang/crates.io-index"\nchecksum = "%s"\n\n' % (n, v, hashlib.sha256((n + v).encode()).hexdigest()) for n, v in d))
    sv = row(f, "cargo", "byteorder", "1.4.3", False, "vendor/byteorder/Cargo.toml", vendored=True)
    w("cargo/vendor/byteorder/Cargo.toml", '[package]\nname = "byteorder"\nversion = "%s"\nedition = "2018"\nlicense = "Unlicense OR MIT"\n' % sv)
    w("cargo/vendor/byteorder/.cargo-checksum.json", jd({"files": {}, "package": hashlib.sha256(("byteorder" + sv).encode()).hexdigest()}))
    w("cargo/vendor/byteorder/src/lib.rs", "//! Vendored copy of upstream byteorder %s, do not edit.\npub trait ByteOrder {}\n" % sv)
    ex = row(f, "eol", "elixir", "1.14.5", True, ".tool-versions", eol_product="elixir")
    w("cargo/.tool-versions", "elixir %s\nrust 1.91.0\n" % ex)
    workflow(f, "release.yml", [("ncipollo/release-action", "1.19.1")], "cargo test --locked")

# 7 composer: composer.json + composer.lock + global.json (dotnet EOL), drift on css-to-inline-styles (json newer than lock)
def composer():
    f = "composer"; lk = "composer.lock"
    ro = [("league/oauth2-client", row(f, "composer", "league/oauth2-client", "2.7.0", True, lk)), ("doctrine/lexer", row(f, "composer", "doctrine/lexer", "2.1.1", True, lk)),
          ("tijsverkoyen/css-to-inline-styles", row(f, "composer", "tijsverkoyen/css-to-inline-styles", "v2.3.0", True, lk, "^2.4.0")),
          ("dragonmantank/cron-expression", row(f, "composer", "dragonmantank/cron-expression", "v3.4.0", True, lk)),
          ("maennchen/zipstream-php", row(f, "composer", "maennchen/zipstream-php", "3.1.1", True, lk)),
          ("carbonphp/carbon-doctrine-types", row(f, "composer", "carbonphp/carbon-doctrine-types", "L", True, lk)),
          ("voku/portable-ascii", row(f, "composer", "voku/portable-ascii", "L", True, lk))]
    dv = [("sebastian/diff", row(f, "composer", "sebastian/diff", "7.0.1", True, lk))]
    dn = row(f, "eol", "dotnet", "6.0.36", True, "global.json", eol_product="dotnet")
    w("composer/global.json", jd({"sdk": {"version": dn, "rollForward": "latestPatch"}}))
    decl = {"tijsverkoyen/css-to-inline-styles": "^2.4.0"}
    c = lambda n, v: decl.get(n, "^" + v.lstrip("v"))
    w("composer/composer.json", jd({"name": "acme/mailer-web", "require": {"php": "^8.2", **{n: c(n, v) for n, v in ro}}, "require-dev": {n: c(n, v) for n, v in dv}}))
    pk = lambda xs: [{"name": n, "version": v, "type": "library", "dist": {"type": "zip", "shasum": ""}} for n, v in xs]
    w("composer/" + lk, jd({"_readme": ["This file locks the dependencies of your project to a known state"], "content-hash": hashlib.md5(b"acme-mailer").hexdigest(),
                            "packages": pk(ro), "packages-dev": pk(dv), "platform": {"php": "^8.2"}, "platform-dev": [], "plugin-api-version": "2.6.0"}))
    workflow(f, "sbom.yml", [("anchore/sbom-action", "0.23.1")], "composer install && vendor/bin/phpunit")

# 8 monorepo: exact-pin package.json (no lock) + PEP 621 pyproject + uv.lock, drift on pycparser, vue 2.7 EOL, vendored npm copy
def mono():
    f = "monorepo"
    n_ = [("sirv", row(f, "npm", "sirv", "2.0.4", True, "web/package.json")), ("confbox", row(f, "npm", "confbox", "L", True, "web/package.json"))]
    vu = row(f, "eol", "vue", "2.7.16", True, "web/package.json", eol_product="vue")
    w("monorepo/web/package.json", jd({"name": "@acme/web", "version": "0.4.0", "private": True, "dependencies": {**dict(n_), "vue": vu}}))
    pyl = "services/api/uv.lock"; pyp = "services/api/pyproject.toml"
    p_ = [("jsonpatch", row(f, "pip", "jsonpatch", "1.33", True, pyl)), ("pycparser", row(f, "pip", "pycparser", "2.21", True, pyl, ">=2.23")),
          ("cssselect", row(f, "pip", "cssselect", "L", True, pyl))]
    dj = {"pycparser": ">=2.23"}
    w("monorepo/" + pyp, '[project]\nname = "acme-api"\nversion = "0.2.0"\nrequires-python = ">=3.10"\ndependencies = [\n' + "".join('    "%s%s",\n' % (n, dj.get(n, "==" + v)) for n, v in p_) + "]\n")
    w("monorepo/" + pyl, "version = 1\nrequires-python = \">=3.10\"\n\n" + "".join('[[package]]\nname = "%s"\nversion = "%s"\nsource = { registry = "https://pypi.org/simple" }\n\n' % x for x in p_))
    workflow(f, "bun.yml", [("oven-sh/setup-bun", "2.1.1")], "npm test --prefix web")
    vv = row(f, "npm", "quansync", "0.2.8", False, "third_party/quansync/package.json", vendored=True)
    w("monorepo/third_party/quansync/package.json", jd({"name": "quansync", "version": vv, "main": "index.js"}))
    w("monorepo/third_party/quansync/index.js", "/**\n * Vendored copy of upstream quansync@%s (MIT), do not edit.\n */\nmodule.exports = (s) => s;\n" % vv)

def check_new():
    """Every row name (registry, action, image, runtime product) must be absent from sets #2-#8 and the top-level truth."""
    base = os.path.dirname(HERE)
    used = {r["name"] for t in glob.glob(base + "/truth/*.json") + glob.glob(base + "/set[2-8]/truth/*.json") for r in json.load(open(t))}
    mine = {r["name"] for rs in ROWS.values() for r in rs}
    assert len(used) > 400 and not (mine & used), sorted(mine & used)
    for fx, rs in ROWS.items():
        assert any(r["eol"] for r in rs), ("no eol row", fx)
    assert sum(len(rs) for rs in ROWS.values()) == 79 and sum(r["decoy"] for rs in ROWS.values() for r in rs) == 13

if __name__ == "__main__":
    for fn in (npm, pip, go, maven, gradle, cargo, composer, mono):
        fn()
    check_new()
    os.makedirs(os.path.join(HERE, "truth"), exist_ok=True)
    for fx, rs in ROWS.items():
        json.dump(rs, open(os.path.join(HERE, "truth", fx + ".json"), "w"), indent=1)
        print(fx, "rows", len(rs), "outdated", sum(not r["decoy"] for r in rs), "decoy", sum(r["decoy"] for r in rs))
    json.dump(DRIFT, open(os.path.join(HERE, "drift.json"), "w"), indent=1)
