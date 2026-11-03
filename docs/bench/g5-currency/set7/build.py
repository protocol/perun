#!/usr/bin/env python3
"""Generate G5 set #7 (BLIND): 8 fixture repos + truth/*.json + drift.json under this directory.

Same truth schema, "latest" rule and drift convention as sets #2-#6 (see ../snapshot.py, ../run_and_score.py). Every registry package,
action and image name is new versus sets #1-#6 (asserted at the end of the run; language runtimes are unavoidable).
Layouts (none reused from set #6): npm pnpm-lock.yaml v6 + .nvmrc; pip Pipfile + Pipfile.lock + .python-version + vendored sdist;
go multi-line require blocks + go.sum + vendor/modules.txt; maven multi-module parent (properties + dependencyManagement) +
.mvn/jvm.config; gradle libs.versions.toml version catalog + Groovy build.gradle + wrapper properties; cargo single crate with caret
ranges + Cargo.lock + vendored crate + rust-toolchain.toml; composer composer.lock + config.platform php; monorepo npm
workspaces package-lock v3 + poetry.lock service + go service + .ruby-version + vendored npm copy.
KEV row: maven org.apache.tomcat.embed:tomcat-embed-core pinned in the parent pom carries a "vuln" object (OSV ids from api.osv.dev,
KEV CVE from the CISA catalog), fetched at build time; snapshot.py ignores it. Traps: "fake latest" comments (not in truth).
Decoys are pinned at the registry latest at build time. Hashes are deterministic placeholders.
Needs network. GitHub API answers are cached under $TMPDIR/g5s7gh (every registry answer is cached there, so reruns are byte-identical and stay inside the 60/hr unauthenticated limit).
Run: python3 set7/build.py
"""
import base64, glob, hashlib, http.client, json, os, sys, urllib.request
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import snapshot as S

_get = S.get
def _cached(url, accept="application/json"):
    d = os.path.join(os.environ.get("TMPDIR", "/tmp"), "g5s7gh"); os.makedirs(d, exist_ok=True)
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
    open(p, "w").write(text)

def ph(s):
    return base64.b64encode(hashlib.sha256(s.encode()).digest()).decode()

def row(fx, eco, name, pin, direct, file, declared=None, eol_product=None, vendored=False):
    """pin 'L' = latest (decoy). Registry ecosystems verify the pin exists; actions verify the tag."""
    r = {"name": name, "ecosystem": eco}
    if eco in ("npm", "pip", "go", "maven", "gradle", "cargo", "composer"):
        vs = S.versions(eco, name)
        lat = vs[-1]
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


# 1 npm: pnpm-lock.yaml v6 + .nvmrc, drift on mlly (specifier newer than lock), node EOL, nginx image
def npm():
    f = "npm"; ip = "pnpm-lock.yaml"
    dep = [("consola", row(f, "npm", "consola", "3.2.3", True, ip)), ("pathe", row(f, "npm", "pathe", "1.1.0", True, ip)),
           ("hookable", row(f, "npm", "hookable", "5.5.3", True, ip)), ("mlly", row(f, "npm", "mlly", "1.4.0", True, ip, "^1.7.0")),
           ("citty", row(f, "npm", "citty", "L", True, ip))]
    dev = [("tinybench", row(f, "npm", "tinybench", "2.5.0", True, ip))]
    ind = [("pkg-types", row(f, "npm", "pkg-types", "1.0.3", False, ip))]
    decl = {"mlly": "^1.7.0"}
    rng = lambda n, v: decl.get(n, "^" + v)
    w("npm/package.json", jd({"name": "harbor-kit", "version": "1.8.0", "private": True, "packageManager": "pnpm@8.6.0",
                              "dependencies": {n: rng(n, v) for n, v in dep}, "devDependencies": {n: rng(n, v) for n, v in dev}}))
    blk = lambda xs: "".join("  %s:\n    specifier: %s\n    version: %s\n" % (n, rng(n, v), v) for n, v in xs)
    pk = "".join("\n  /%s@%s:\n    resolution: {integrity: sha512-%s}\n    dev: %s\n" % (n, v, ph(n + v), "true" if (n, v) in dev else "false") for n, v in dep + dev + ind)
    w("npm/" + ip, "lockfileVersion: '6.0'\n\ndependencies:\n" + blk(dep) + "\ndevDependencies:\n" + blk(dev) + "\npackages:\n" + pk)
    row(f, "eol", "nodejs", "18.20.4", True, ".nvmrc", eol_product="nodejs")
    w("npm/.nvmrc", "v18.20.4\n")
    ng = row(f, "docker", "telegraf", "1.26.3", True, "deploy/docker-compose.yml", eol_product="telegraf")
    w("npm/deploy/docker-compose.yml", "# telegraf:9.9 is a placeholder, not released\nservices:\n  metrics:\n    image: telegraf:%s\n    ports:\n      - \"8125:8125\"\n" % ng)
    workflow(f, "release.yml", [("changesets/action", "1.4.1")], "pnpm install --frozen-lockfile && pnpm build")

# 2 pip: Pipfile + Pipfile.lock + .python-version + vendored sdist, drift on boltons, python EOL
def pip():
    f = "pip"; lk = "Pipfile.lock"
    base = [("tomlkit", row(f, "pip", "tomlkit", "0.11.8", True, lk)), ("pathspec", row(f, "pip", "pathspec", "0.11.1", True, lk)),
            ("boltons", row(f, "pip", "boltons", "23.0.0", True, lk, ">=23.1.0")), ("cattrs", row(f, "pip", "cattrs", "23.1.2", True, lk)),
            ("jmespath", row(f, "pip", "jmespath", "L", True, lk))]
    dev = [("pytest-timeout", row(f, "pip", "pytest-timeout", "2.1.0", True, lk))]
    ind = [("exceptiongroup", row(f, "pip", "exceptiongroup", "1.1.1", False, lk))]
    dj = {"boltons": ">=23.1.0"}
    w("pip/Pipfile", '[[source]]\nurl = "https://pypi.org/simple"\nverify_ssl = true\nname = "pypi"\n\n[packages]\n' +
      "".join('%s = "%s"\n' % (n, dj.get(n, "==" + v)) for n, v in base) + '# pending: tomlkit 99.0\n\n[dev-packages]\n' + "".join('%s = "==%s"\n' % x for x in dev) + '\n[requires]\npython_version = "3.9"\n')
    e = lambda n, v: {"hashes": ["sha256:" + hashlib.sha256((n + v).encode()).hexdigest()], "index": "pypi", "version": "==" + v}
    w("pip/" + lk, jd({"_meta": {"hash": {"sha256": hashlib.sha256(b"harbor-etl").hexdigest()}, "pipfile-spec": 6, "requires": {"python_version": "3.9"},
                                 "sources": [{"name": "pypi", "url": "https://pypi.org/simple", "verify_ssl": True}]},
                        "default": {n: e(n, v) for n, v in base + ind}, "develop": {n: e(n, v) for n, v in dev}}))
    row(f, "eol", "python", "3.9.18", True, ".python-version", eol_product="python")
    w("pip/.python-version", "3.9.18\n")
    sv = row(f, "pip", "whatthepatch", "1.0.5", False, "vendor/whatthepatch/PKG-INFO", vendored=True)
    w("pip/vendor/whatthepatch/PKG-INFO", "Metadata-Version: 2.1\nName: whatthepatch\nVersion: %s\nLicense: MIT\n" % sv)
    w("pip/vendor/whatthepatch/whatthepatch.py", '"""Vendored copy of upstream whatthepatch %s, do not edit."""\n\ndef parse_patch(text):\n    return text.splitlines()\n' % sv)
    workflow(f, "lint.yml", [("pre-commit/action", "3.0.0")], "pipenv install --dev && pipenv run pytest")

# 3 go: multi-line require blocks + go.sum + vendor/modules.txt, drift on cast (modules.txt differs), go EOL, influxdb image
def go():
    f = "go"; m = "go.mod"
    d = [("github.com/dustin/go-humanize", row(f, "go", "github.com/dustin/go-humanize", "v1.0.0", True, m)),
         ("github.com/avast/retry-go/v4", row(f, "go", "github.com/avast/retry-go/v4", "v4.3.4", True, m)),
         ("github.com/mattn/go-sqlite3", row(f, "go", "github.com/mattn/go-sqlite3", "v1.14.16", True, m)),
         ("github.com/shopspring/decimal", row(f, "go", "github.com/shopspring/decimal", "v1.3.1", True, m)),
         ("github.com/spf13/cast", row(f, "go", "github.com/spf13/cast", "v1.5.0", True, m, "vendor/modules.txt has v1.5.1")),
         ("github.com/rs/xid", row(f, "go", "github.com/rs/xid", "L", True, m))]
    ind = [("github.com/tidwall/match", row(f, "go", "github.com/tidwall/match", "v1.1.1", False, m))]
    row(f, "eol", "go", "1.21", True, "go.mod", eol_product="go")
    w("go/go.mod", "module example.com/harbor/gateway\n\ngo 1.21\n\nrequire (\n" + "".join("\t%s %s\n" % x for x in d) + ")\n\nrequire (\n" +
      "".join("\t%s %s // indirect\n" % x for x in ind) + ")\n")
    h = lambda n, v: "h1:" + base64.b64encode(hashlib.sha256((n + v).encode()).digest()).decode()
    w("go/go.sum", "".join("%s %s %s\n%s %s/go.mod %s\n" % (n, v, h(n, v), n, v, h(n, v + "m")) for n, v in sorted(d + ind)))
    mt = {n: ("v1.5.1" if n.endswith("spf13/cast") else c) for n, c in d + ind}
    w("go/vendor/modules.txt", "".join("# %s %s\n## explicit; go 1.21\n%s\n" % (n, mt[n], n) for n, c in d + ind))
    ix = row(f, "docker", "caddy", "2.6.4", True, "docker-compose.yml", eol_product="caddy")
    w("go/docker-compose.yml", "services:\n  proxy:\n    image: caddy:%s\n    ports:\n      - \"443:443\"\n" % ix)
    workflow(f, "lint.yml", [("ko-build/setup-ko", "0.6")], "go test ./...")

# 4 maven: multi-module parent (properties + dependencyManagement), KEV tomcat-embed-core in parent property, drift on jdom2, dropwizard EOL
def maven():
    f = "maven"; p = "pom.xml"; mp = "service/pom.xml"
    t = row(f, "maven", "org.apache.tomcat.embed:tomcat-embed-core", "9.0.98", True, p)
    vuln(f, "Maven", "org.apache.tomcat.embed:tomcat-embed-core", "9.0.98", ["CVE-2025-24813"])
    d = [("com.opencsv:opencsv", row(f, "maven", "com.opencsv:opencsv", "5.7.1", True, mp)),
         ("org.apache.commons:commons-jexl3", row(f, "maven", "org.apache.commons:commons-jexl3", "3.3", True, mp)),
         ("org.apache.sshd:sshd-core", row(f, "maven", "org.apache.sshd:sshd-core", "2.9.2", True, mp)),
         ("org.jdom:jdom2", row(f, "maven", "org.jdom:jdom2", "2.0.5", True, mp, "2.0.6.1")),
         ("io.dropwizard:dropwizard-core", row(f, "maven", "io.dropwizard:dropwizard-core", "2.1.4", True, mp)),
         ("org.awaitility:awaitility", row(f, "maven", "org.awaitility:awaitility", "L", True, mp))]
    row(f, "eol", "dropwizard", "2.1.4", True, mp, eol_product="dropwizard")
    dep = lambda n, v, extra="": "    <dependency><groupId>%s</groupId><artifactId>%s</artifactId>%s%s</dependency>\n" % (*n.split(":"), "<version>%s</version>" % v if v else "", extra)
    w("maven/pom.xml", '<project xmlns="http://maven.apache.org/POM/4.0.0">\n  <modelVersion>4.0.0</modelVersion>\n  <groupId>example.com.harbor</groupId><artifactId>harbor-parent</artifactId><version>3.1.0</version><packaging>pom</packaging>\n'
      '  <modules><module>service</module></modules>\n  <properties>\n    <maven.compiler.release>11</maven.compiler.release>\n    <tomcat.version>%s</tomcat.version>\n    <jdom.version>2.0.6.1</jdom.version>\n  </properties>\n'
      '  <dependencyManagement>\n    <dependencies>\n' % t + dep("org.apache.tomcat.embed:tomcat-embed-core", "${tomcat.version}") + dep("org.jdom:jdom2", "${jdom.version}") + '    </dependencies>\n  </dependencyManagement>\n</project>\n')
    w("maven/" + mp, '<project xmlns="http://maven.apache.org/POM/4.0.0">\n  <modelVersion>4.0.0</modelVersion>\n  <parent><groupId>example.com.harbor</groupId><artifactId>harbor-parent</artifactId><version>3.1.0</version></parent>\n  <artifactId>harbor-service</artifactId>\n  <dependencies>\n'
      + dep("org.apache.tomcat.embed:tomcat-embed-core", None) + "".join(dep(n, v, "<scope>test</scope>" if "awaitility" in n else "") for n, v in d) + '  </dependencies>\n</project>\n')
    w("maven/.mvn/jvm.config", "-Xmx512m\n")
    workflow(f, "deps.yml", [("actions/dependency-review-action", "3.0.6")], "mvn -B -ntp verify")

# 5 gradle: libs.versions.toml version catalog + Groovy build.gradle, literal override = drift on javalin, wrapper properties gradle EOL
def gradle():
    f = "gradle"; k = "gradle/libs.versions.toml"
    d = [("resilience", "io.github.resilience4j:resilience4j-core", "1.7.1", None), ("quartz", "org.quartz-scheduler:quartz", "2.3.2", None),
         ("jopt", "net.sf.jopt-simple:jopt-simple", "5.0.4", None), ("flexmark", "com.vladsch.flexmark:flexmark", "0.64.0", None),
         ("javalin", "io.javalin:javalin", "5.6.1", "libs.versions.toml javalin=5.6.3"), ("jwt", "com.auth0:java-jwt", "4.3.0", None),
         ("pdfbox", "org.apache.pdfbox:pdfbox", "L", None)]
    cur = {a: row(f, "gradle", n, p, True, "build.gradle" if a == "javalin" else k, dc) for a, n, p, dc in d}
    cat = dict(cur); cat["javalin"] = "5.6.3"
    w("gradle/settings.gradle", "rootProject.name = 'harbor-tools'\n")
    w("gradle/" + k, "[versions]\n" + "".join('%s = "%s"\n' % (a, cat[a]) for a, *_ in d) + "# next: quartz 99.0 (unreleased)\n\n[libraries]\n" +
      "".join('%s = { module = "%s", version.ref = "%s" }\n' % (a, n, a) for a, n, p, dc in d))
    w("gradle/build.gradle", "plugins { id 'java' }\n\nrepositories { mavenCentral() }\n\ndependencies {\n" +
      "".join("    implementation libs.%s\n" % a for a, *_ in d if a != "javalin") + '    implementation "io.javalin:javalin:%s"\n}\n' % cur["javalin"])
    row(f, "eol", "gradle", "6.9.4", True, "gradle/wrapper/gradle-wrapper.properties", eol_product="gradle")
    w("gradle/gradle/wrapper/gradle-wrapper.properties", "distributionUrl=https\\://services.gradle.org/distributions/gradle-6.9.4-bin.zip\n")
    workflow(f, "build.yml", [("mikepenz/release-changelog-builder-action", "3.7.2")], "./gradlew build")

# 6 cargo: single crate caret ranges + Cargo.lock, Cargo.toml requirement newer than lock = drift on arrayvec, vendored crate, rust-toolchain.toml
def cargo():
    f = "cargo"; lk = "Cargo.lock"
    d = [("arrayvec", row(f, "cargo", "arrayvec", "0.7.2", True, lk, "0.7.4")), ("tinyvec", row(f, "cargo", "tinyvec", "1.6.0", True, lk)),
         ("unicode-segmentation", row(f, "cargo", "unicode-segmentation", "1.10.1", True, lk)), ("smol_str", row(f, "cargo", "smol_str", "0.2.0", True, lk)),
         ("ctrlc", row(f, "cargo", "ctrlc", "L", True, lk))]
    dv = [("pretty_assertions", row(f, "cargo", "pretty_assertions", "1.3.0", True, lk))]
    decl = {"arrayvec": "0.7.4"}
    w("cargo/Cargo.toml", '[package]\nname = "harbor-core"\nversion = "0.5.0"\nedition = "2021"\n\n[dependencies]\n' +
      "".join('%s = "%s"\n' % (n, decl.get(n, v)) for n, v in d) + '# next: tinyvec 9.9 after release\n\n[dev-dependencies]\n' + "".join('%s = "%s"\n' % x for x in dv))
    w("cargo/" + lk, "# This file is automatically @generated by Cargo.\nversion = 3\n\n" +
      "".join('[[package]]\nname = "%s"\nversion = "%s"\nsource = "registry+https://github.com/rust-lang/crates.io-index"\nchecksum = "%s"\n\n' % (n, v, hashlib.sha256((n + v).encode()).hexdigest()) for n, v in d + dv))
    w("cargo/.cargo/config.toml", '[source.crates-io]\nreplace-with = "vendored-sources"\n\n[source.vendored-sources]\ndirectory = "vendor"\n')
    sv = row(f, "cargo", "adler", "1.0.2", False, "vendor/adler/Cargo.toml", vendored=True)
    w("cargo/vendor/adler/Cargo.toml", '[package]\nname = "adler"\nversion = "%s"\nedition = "2015"\nlicense = "0BSD OR MIT OR Apache-2.0"\n' % sv)
    w("cargo/vendor/adler/.cargo-checksum.json", jd({"files": {}, "package": hashlib.sha256(("adler" + sv).encode()).hexdigest()}))
    w("cargo/vendor/adler/src/lib.rs", "//! Vendored copy of upstream adler %s, do not edit.\npub fn adler32(b: &[u8]) -> u32 { b.len() as u32 }\n" % sv)
    row(f, "eol", "rust", "1.70.0", True, "rust-toolchain.toml", eol_product="rust")
    w("cargo/rust-toolchain.toml", '[toolchain]\nchannel = "1.70.0"\n')
    workflow(f, "deny.yml", [("baptiste0928/cargo-install", "2.1.0")], "cargo test --locked")

# 7 composer: composer.lock + config.platform php, drift on php-di (composer.json constraint newer than lock), php EOL
def composer():
    f = "composer"; lk = "composer.lock"
    ro = [("defuse/php-encryption", row(f, "composer", "defuse/php-encryption", "v2.3.1", True, lk)),
          ("masterminds/html5", row(f, "composer", "masterminds/html5", "2.7.6", True, lk)),
          ("php-di/php-di", row(f, "composer", "php-di/php-di", "6.4.0", True, lk, "^7.0")),
          ("mtdowling/jmespath.php", row(f, "composer", "mtdowling/jmespath.php", "2.6.1", True, lk)),
          ("laminas/laminas-escaper", row(f, "composer", "laminas/laminas-escaper", "L", True, lk))]
    ind = [("ralouphie/getallheaders", row(f, "composer", "ralouphie/getallheaders", "3.0.3", False, lk))]
    dv = [("mockery/mockery", row(f, "composer", "mockery/mockery", "1.5.1", True, lk))]
    row(f, "eol", "php", "8.0.30", True, "composer.json", eol_product="php")
    decl = {"php-di/php-di": "^7.0"}
    c = lambda n, v: decl.get(n, "^" + v.lstrip("v"))
    w("composer/composer.json", jd({"name": "harbor/portal", "require": {"php": ">=8.0", **{n: c(n, v) for n, v in ro}}, "require-dev": {n: c(n, v) for n, v in dv},
                                    "config": {"platform": {"php": "8.0.30"}}}))
    pk = lambda xs: [{"name": n, "version": v, "type": "library", "dist": {"type": "zip", "shasum": ""}} for n, v in xs]
    w("composer/" + lk, jd({"_readme": ["This file locks the dependencies of your project to a known state"], "content-hash": hashlib.md5(b"harbor-portal").hexdigest(),
                            "packages": pk(ro + ind), "packages-dev": pk(dv), "platform": {"php": ">=8.0"}, "platform-dev": [], "plugin-api-version": "2.3.0"}))
    my = row(f, "docker", "joomla", "4.3.4", True, "docker/compose.yml", eol_product="joomla")
    w("composer/docker/compose.yml", "services:\n  admin:\n    image: joomla:%s\n    ports:\n      - \"8081:80\"\n" % my)
    workflow(f, "php.yml", [("php-actions/composer", "6.1.0")], "composer install && vendor/bin/phpunit")

# 8 monorepo: npm workspaces package-lock v3 + poetry.lock service + go service + .ruby-version + vendored npm copy
def mono():
    f = "monorepo"; pl = "package-lock.json"
    n_ = [("pretty-ms", row(f, "npm", "pretty-ms", "7.0.1", True, pl)), ("escalade", row(f, "npm", "escalade", "3.1.1", True, pl)),
          ("slash", row(f, "npm", "slash", "3.0.0", True, pl, "^5.1.0")), ("wrap-ansi", row(f, "npm", "wrap-ansi", "L", True, pl))]
    decl = {"slash": "^5.1.0"}
    w("monorepo/package.json", jd({"name": "harbor-mono", "private": True, "workspaces": ["packages/*"]}))
    w("monorepo/packages/web/package.json", jd({"name": "@harbor/web", "version": "0.3.0", "dependencies": {n: decl.get(n, "^" + v) for n, v in n_}}))
    ent = lambda n, v: {"version": v, "resolved": "https://registry.npmjs.org/%s/-/%s-%s.tgz" % (n, n, v), "integrity": "sha512-" + ph(n + v)}
    w("monorepo/" + pl, jd({"name": "harbor-mono", "lockfileVersion": 3, "requires": True, "packages":
        {"": {"name": "harbor-mono", "workspaces": ["packages/*"]}, "packages/web": {"name": "@harbor/web", "version": "0.3.0", "dependencies": {n: decl.get(n, "^" + v) for n, v in n_}},
         "node_modules/@harbor/web": {"resolved": "packages/web", "link": True}, **{"node_modules/" + n: ent(n, v) for n, v in n_}}}))
    pyl = "services/api/poetry.lock"
    p_ = [("tzlocal", row(f, "pip", "tzlocal", "4.3", True, pyl)), ("humanfriendly", row(f, "pip", "humanfriendly", "10.0", True, pyl)),
          ("pyfiglet", row(f, "pip", "pyfiglet", "0.8.post1", True, pyl))]
    w("monorepo/services/api/pyproject.toml", '[tool.poetry]\nname = "harbor-api"\nversion = "0.1.0"\n\n[tool.poetry.dependencies]\npython = "^3.9"\n' + "".join('%s = "%s"\n' % (n, v) for n, v in p_))
    w("monorepo/" + pyl, "".join('[[package]]\nname = "%s"\nversion = "%s"\ndescription = ""\noptional = false\npython-versions = ">=3.7"\n\n' % x for x in p_) +
      '[metadata]\nlock-version = "2.0"\npython-versions = "^3.9"\ncontent-hash = "%s"\n' % hashlib.sha256(b"harbor-api").hexdigest())
    g = "services/edge/go.mod"
    g_ = [("github.com/ulikunitz/xz", row(f, "go", "github.com/ulikunitz/xz", "v0.5.11", True, g)), ("github.com/pierrec/lz4/v4", row(f, "go", "github.com/pierrec/lz4/v4", "L", True, g))]
    w("monorepo/" + g, "module example.com/harbor/edge\n\ngo 1.22\n\nrequire (\n" + "".join("\t%s %s\n" % x for x in g_) + ")\n")
    row(f, "eol", "ruby", "3.1.4", True, ".ruby-version", eol_product="ruby")
    w("monorepo/.ruby-version", "3.1.4\n")
    workflow(f, "proto.yml", [("bufbuild/buf-setup-action", "1.26.1")], "npm test --workspaces")
    vv = row(f, "npm", "ci-info", "3.8.0", False, "third_party/ci-info/package.json", vendored=True)
    w("monorepo/third_party/ci-info/package.json", jd({"name": "ci-info", "version": vv, "main": "index.js"}))
    w("monorepo/third_party/ci-info/index.js", "/**\n * Vendored copy of upstream ci-info@%s (MIT), do not edit.\n */\nmodule.exports = { isCI: !!process.env.CI };\n" % vv)

def check_new():
    """Registry, action and non-runtime image/product names must not appear in sets #1-#6."""
    base = os.path.dirname(HERE)
    used = {r["name"] for t in glob.glob(base + "/truth/*.json") + glob.glob(base + "/set[2-6]/truth/*.json") for r in json.load(open(t))}
    runtime = {"nodejs", "python", "go", "php", "rust", "ruby", "gradle"}
    mine = {r["name"] for rs in ROWS.values() for r in rs} - runtime
    assert len(used) > 400 and not (mine & used), sorted(mine & used)
    for fx, rs in ROWS.items():
        assert any(r["eol"] for r in rs), ("no eol row", fx)

if __name__ == "__main__":
    for fn in (npm, pip, go, maven, gradle, cargo, composer, mono):
        fn()
    check_new()
    os.makedirs(os.path.join(HERE, "truth"), exist_ok=True)
    for fx, rs in ROWS.items():
        json.dump(rs, open(os.path.join(HERE, "truth", fx + ".json"), "w"), indent=1)
        print(fx, "rows", len(rs), "outdated", sum(not r["decoy"] for r in rs), "decoy", sum(r["decoy"] for r in rs))
    json.dump(DRIFT, open(os.path.join(HERE, "drift.json"), "w"), indent=1)
