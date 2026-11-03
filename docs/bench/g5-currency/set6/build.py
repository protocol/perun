#!/usr/bin/env python3
"""Generate G5 set #6: 8 fixture repos + truth/*.json + drift.json under this directory.

Same truth schema and "latest" rule as sets #2-#5 (see ../snapshot.py). Every registry package, action and image name is new
versus sets #1-#5 (asserted at the end of the run) (language runtimes python, go, php, rust, nodejs are unavoidable). Layouts (none reused from sets #1-#5): npm-shrinkwrap.json v1 + optionalDependencies + .tool-versions, pip pyproject PEP 621
extras + uv.lock, go single-line requires + replace + vendor/modules.txt, maven single pom with profile + dependencyManagement,
gradle buildSrc Deps.kt constants + gradle.properties, cargo virtual workspace with exact "=" pins (no lockfile) + vendored crate,
composer vendor/composer/installed.json (no lock) + .php-version, monorepo yarn berry lock + setup.py + go replace/exclude + mise.toml.
KEV row: maven org.apache.activemq:activemq-broker pinned 5.17.5 carries a "vuln" object (OSV ids from api.osv.dev, KEV CVE from
the CISA catalog), fetched at build time; snapshot.py ignores it. Traps: "fake latest" comments (not in truth).
Decoys are pinned at the registry latest at build time. Hashes are deterministic placeholders.
Needs network. GitHub API answers are cached under $TMPDIR/g5s6gh so reruns stay inside the 60/hr unauthenticated limit.
Run: python3 set6/build.py
"""
import base64, glob, hashlib, http.client, json, os, sys, urllib.request
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import snapshot as S

_get = S.get
def _cached(url, accept="application/json"):
    if "api.github.com" not in url:
        return _get(url, accept)
    d = os.path.join(os.environ.get("TMPDIR", "/tmp"), "g5s6gh"); os.makedirs(d, exist_ok=True)
    p = os.path.join(d, hashlib.md5(url.encode()).hexdigest())
    if not os.path.exists(p):
        r = _get(url, accept)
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

# 1 npm: npm-shrinkwrap.json (lockfile v1) + dev/optional deps + .tool-versions, drift on jose + ajv, node EOL, kong image
def npm():
    f = "npm"; ip = "npm-shrinkwrap.json"
    dep = [("ky", row(f, "npm", "ky", "0.33.3", True, ip)), ("kleur", row(f, "npm", "kleur", "4.1.5", True, ip)),
           ("got", row(f, "npm", "got", "11.8.6", True, ip)), ("jose", row(f, "npm", "jose", "4.14.4", True, ip, "^5.0.0")),
           ("mri", row(f, "npm", "mri", "L", True, ip))]
    dev = [("ajv", row(f, "npm", "ajv", "6.12.6", True, ip, "^8.12.0")), ("bottleneck", row(f, "npm", "bottleneck", "2.19.5", True, ip))]
    opt = [("fflate", row(f, "npm", "fflate", "L", True, ip))]
    ind = [("tiny-invariant", row(f, "npm", "tiny-invariant", "1.3.1", False, ip))]
    decl = {"jose": "^5.0.0", "ajv": "^8.12.0"}
    rng = lambda n, v: decl.get(n, "^" + v)
    w("npm/package.json", jd({"name": "orbit-cli", "version": "2.3.0", "dependencies": {n: rng(n, v) for n, v in dep},
                              "devDependencies": {n: rng(n, v) for n, v in dev}, "optionalDependencies": {n: rng(n, v) for n, v in opt}}))
    ent = lambda n, v, **k: {"version": v, "resolved": "https://registry.npmjs.org/%s/-/%s-%s.tgz" % (n, n, v), "integrity": "sha512-" + ph(n + v), **k}
    w("npm/" + ip, jd({"name": "orbit-cli", "version": "2.3.0", "lockfileVersion": 1, "requires": True, "dependencies":
        {n: ent(n, v, **({"dev": True} if (n, v) in dev else {}), **({"optional": True} if (n, v) in opt else {})) for n, v in dep + dev + opt + ind}}))
    row(f, "eol", "nodejs", "16.20.2", True, ".tool-versions", eol_product="nodejs")
    w("npm/.tool-versions", "nodejs 16.20.2\n")
    kg = row(f, "docker", "kong", "2.8.3", True, "deploy/compose.yaml", eol_product="kong")
    w("npm/deploy/compose.yaml", "# kong:99.0 is on the roadmap, not released\nservices:\n  gateway:\n    image: kong:%s\n    environment:\n      KONG_DATABASE: \"off\"\n" % kg)
    workflow(f, "docs.yml", [("JamesIves/github-pages-deploy-action", "4.4.3")], "npm run docs")

# 2 pip: pyproject PEP 621 (dependencies + optional-dependencies) + uv.lock, drift on xmltodict, python image EOL
def pip():
    f = "pip"; lk = "uv.lock"
    base = [("typer", row(f, "pip", "typer", "0.9.0", True, lk)), ("wrapt", row(f, "pip", "wrapt", "1.15.0", True, lk)),
            ("pluggy", row(f, "pip", "pluggy", "1.2.0", True, lk)), ("xmltodict", row(f, "pip", "xmltodict", "0.13.0", True, lk, ">=0.14.0")),
            ("dnspython", row(f, "pip", "dnspython", "L", True, lk)), ("python-slugify", row(f, "pip", "python-slugify", "8.0.1", True, lk))]
    dev = [("zipp", row(f, "pip", "zipp", "3.15.0", True, lk))]
    ind = [("shellingham", row(f, "pip", "shellingham", "1.5.4", False, lk)), ("tomli", row(f, "pip", "tomli", "L", False, lk))]
    dj = {"xmltodict": ">=0.14.0"}
    w("pip/pyproject.toml", '[project]\nname = "orbit-batch"\nversion = "0.4.0"\nrequires-python = ">=3.8"\ndependencies = [\n' +
      "".join('    "%s%s",\n' % (n, dj.get(n, "==" + v)) for n, v in base) + ']\n# pending: typer 99.0\n\n[project.optional-dependencies]\ndev = [\n' + "".join('    "%s==%s",\n' % x for x in dev) + ']\n')
    w("pip/" + lk, 'version = 1\nrequires-python = ">=3.8"\n\n' + "\n".join('[[package]]\nname = "%s"\nversion = "%s"\nsource = { registry = "https://pypi.org/simple" }\n' % x for x in base + dev + ind))
    py = row(f, "docker", "python", "3.8.18", True, "Dockerfile", eol_product="python")
    w("pip/Dockerfile", "FROM python:%s\nWORKDIR /app\nCOPY pyproject.toml uv.lock ./\nRUN pip install .\n" % py)
    workflow(f, "uv.yml", [("astral-sh/setup-uv", "3.2.4"), ("release-drafter/release-drafter", "L")], "uv sync && uv run pytest")

# 3 go: single-line requires + replace + vendor/modules.txt, drift on cron (modules.txt differs), go EOL, neo4j image
def go():
    f = "go"; m = "go.mod"
    d = [("github.com/olekukonko/tablewriter", row(f, "go", "github.com/olekukonko/tablewriter", "v0.0.5", True, m)),
         ("github.com/cenkalti/backoff/v4", row(f, "go", "github.com/cenkalti/backoff/v4", "v4.2.0", True, m)),
         ("github.com/hashicorp/go-version", row(f, "go", "github.com/hashicorp/go-version", "v1.6.0", True, m)),
         ("github.com/robfig/cron/v3", row(f, "go", "github.com/robfig/cron/v3", "v3.0.0", True, m, "vendor/modules.txt has v3.0.1")),
         ("github.com/dgraph-io/ristretto", row(f, "go", "github.com/dgraph-io/ristretto", "v0.1.1", True, m)),
         ("github.com/segmentio/ksuid", row(f, "go", "github.com/segmentio/ksuid", "L", True, m))]
    ind = [("github.com/mattn/go-isatty", row(f, "go", "github.com/mattn/go-isatty", "v0.0.16", False, m))]
    row(f, "eol", "go", "1.19", True, "go.mod", eol_product="go")
    w("go/go.mod", "module example.com/orbit/svc\n\ngo 1.19\n\n" + "".join("require %s %s\n" % x for x in d) + "require %s %s // indirect\n\nreplace example.com/orbit/shared => ./shared\n\nexclude github.com/dgraph-io/ristretto v0.1.0\n" % ind[0])
    w("go/shared/go.mod", "module example.com/orbit/shared\n\ngo 1.19\n")
    mt = {n: ("v3.0.1" if n.endswith("cron/v3") else c) for n, c in d + ind}
    w("go/vendor/modules.txt", "".join("# %s %s\n## explicit; go 1.19\n%s\n" % (n, mt[n], n) for n, c in d + ind))
    nj = row(f, "docker", "neo4j", "4.4.30", True, "compose.yaml", eol_product="neo4j")
    w("go/compose.yaml", "services:\n  graph:\n    image: neo4j:%s\n    ports:\n      - \"7687:7687\"\n" % nj)
    workflow(f, "infra.yml", [("hashicorp/setup-terraform", "2.0.3")], "go test ./...")

# 4 maven: single pom + dependencyManagement + profile, literal override = drift on jdbi3-core, KEV/OSV pin activemq-broker 5.17.5, spring-framework EOL, solr image
def maven():
    f = "maven"; p = "pom.xml"
    d = [("org.apache.activemq:activemq-broker", row(f, "maven", "org.apache.activemq:activemq-broker", "5.17.5", True, p)),
         ("com.google.guava:guava", row(f, "maven", "com.google.guava:guava", "31.1-jre", True, p)),
         ("io.vavr:vavr", row(f, "maven", "io.vavr:vavr", "0.10.4", True, p)),
         ("org.antlr:antlr4-runtime", row(f, "maven", "org.antlr:antlr4-runtime", "L", True, p)),
         ("org.jdbi:jdbi3-core", row(f, "maven", "org.jdbi:jdbi3-core", "3.38.0", True, p, "3.45.0")),
         ("org.springframework:spring-core", row(f, "maven", "org.springframework:spring-core", "5.3.30", True, p))]
    it = [("org.testcontainers:testcontainers", row(f, "maven", "org.testcontainers:testcontainers", "1.18.3", True, p))]
    vuln(f, "Maven", "org.apache.activemq:activemq-broker", "5.17.5", ["CVE-2023-46604"])
    row(f, "eol", "spring-framework", "5.3.30", True, p, eol_product="spring-framework")
    dep = lambda n, v: "    <dependency><groupId>%s</groupId><artifactId>%s</artifactId>%s</dependency>\n" % (*n.split(":"), "<version>%s</version>" % v if v else "")
    w("maven/.mvn/maven.config", "-B\n-ntp\n")
    w("maven/pom.xml", '<project xmlns="http://maven.apache.org/POM/4.0.0">\n  <modelVersion>4.0.0</modelVersion>\n  <groupId>example.com.orbit</groupId><artifactId>orbit-broker</artifactId><version>1.0.0</version>\n'
      '  <properties>\n    <maven.compiler.release>11</maven.compiler.release>\n  </properties>\n  <dependencyManagement>\n    <dependencies>\n'
      + dep("org.jdbi:jdbi3-core", "3.45.0") + '    </dependencies>\n  </dependencyManagement>\n  <dependencies>\n'
      + "".join(dep(n, v) for n, v in d) + '  </dependencies>\n  <profiles>\n    <profile>\n      <id>it</id>\n      <dependencies>\n'
      + "".join(dep(n, v) for n, v in it) + '      </dependencies>\n    </profile>\n  </profiles>\n</project>\n')
    sl = row(f, "docker", "solr", "8.11.2", True, "docker-compose.yml", eol_product="solr")
    w("maven/docker-compose.yml", "services:\n  search:\n    image: solr:%s\n    ports:\n      - \"8983:8983\"\n" % sl)
    workflow(f, "helm.yml", [("azure/setup-helm", "3.5")], "mvn -B verify")

# 5 gradle: buildSrc Deps.kt constants (Kotlin DSL), drift on jooq via gradle.properties, redmine decoy image
def gradle():
    f = "gradle"; k = "buildSrc/src/main/kotlin/Deps.kt"
    d = [("ktor", "io.ktor:ktor-client-core", "2.2.4", True, None), ("zxing", "com.google.zxing:core", "3.5.1", True, None),
         ("asm", "org.ow2.asm:asm", "9.4", True, None), ("jooq", "org.jooq:jooq", "3.18.0", True, "gradle.properties jooqVersion=3.19.0"),
         ("kaml", "com.charleskorn.kaml:kaml", "0.54.0", True, None), ("jsonschema", "com.networknt:json-schema-validator", "1.0.87", True, None),
         ("mariadb", "org.mariadb.jdbc:mariadb-java-client", "3.1.4", True, None), ("javaparser", "com.github.javaparser:javaparser-core", "L", True, None),
         ("grpc", "io.grpc:grpc-core", "L", False, None)]
    cur = {a: row(f, "gradle", n, p, dr, k, dc) for a, n, p, dr, dc in d}
    w("gradle/settings.gradle.kts", 'rootProject.name = "orbit-tools"\ninclude("app")\n')
    w("gradle/" + k, "object Deps {\n" + "".join('    const val %s = "%s:%s"\n' % (a, n, cur[a]) for a, n, p, dr, dc in d) + "}\n// next: ktor 99.0 (unreleased)\n")
    w("gradle/buildSrc/build.gradle.kts", "plugins { `kotlin-dsl` }\nrepositories { mavenCentral() }\n")
    w("gradle/gradle.properties", "jooqVersion=3.19.0\norg.gradle.jvmargs=-Xmx1g\n")
    w("gradle/app/build.gradle.kts", 'plugins { kotlin("jvm") version "1.9.0" }\n\ndependencies {\n' + "".join("    implementation(Deps.%s)\n" % a for a, *_ in d[:8]) + "}\n")
    rm = row(f, "docker", "redmine", "L", True, "ci/docker-compose.yml", eol_product="redmine")
    w("gradle/ci/docker-compose.yml", "services:\n  tracker:\n    image: redmine:%s\n" % rm)
    workflow(f, "sign.yml", [("crazy-max/ghaction-import-gpg", "5.3.0")], "./gradlew build")

# 6 cargo: virtual workspace, [workspace.dependencies] exact "=" pins and no lockfile, member literal override = drift on bumpalo, vendored crate, .tool-versions rust
def cargo():
    f = "cargo"; m = "Cargo.toml"
    d = [("flate2", row(f, "cargo", "flate2", "1.0.25", True, m)), ("crc32fast", row(f, "cargo", "crc32fast", "1.3.2", True, m)),
         ("sha2", row(f, "cargo", "sha2", "0.10.6", True, m)), ("crossbeam-channel", row(f, "cargo", "crossbeam-channel", "0.5.8", True, m)),
         ("bumpalo", row(f, "cargo", "bumpalo", "3.12.0", True, m, "3.13.0")), ("fnv", row(f, "cargo", "fnv", "L", True, m))]
    t = [("lz4_flex", row(f, "cargo", "lz4_flex", "0.10.0", True, "crates/cli/Cargo.toml"))]
    decl = {"bumpalo": "3.13.0"}
    w("cargo/Cargo.toml", '[workspace]\nmembers = ["crates/engine", "crates/cli"]\nresolver = "2"\n\n[workspace.dependencies]\n' +
      "".join('%s = "=%s"\n' % (n, decl.get(n, v)) for n, v in d) + '# next: flate2 9.9 after release\n')
    w("cargo/crates/engine/Cargo.toml", '[package]\nname = "orbit-engine"\nversion = "0.2.0"\nedition = "2021"\n\n[dependencies]\n' + "".join("%s = { workspace = true }\n" % n for n, v in d if n != "bumpalo"))
    w("cargo/crates/cli/Cargo.toml", '[package]\nname = "orbit-cli"\nversion = "0.2.0"\nedition = "2021"\n\n[dependencies]\norbit-engine = { path = "../engine" }\nbumpalo = "=%s"\n\n[target.\'cfg(unix)\'.dependencies]\nlz4_flex = "=%s"\n' % (d[4][1], t[0][1]))
    sv = row(f, "cargo", "unicode-width", "0.1.10", False, "vendor/unicode-width/Cargo.toml", vendored=True)
    w("cargo/vendor/unicode-width/Cargo.toml", '[package]\nname = "unicode-width"\nversion = "%s"\nedition = "2018"\nlicense = "MIT OR Apache-2.0"\n' % sv)
    w("cargo/vendor/unicode-width/src/lib.rs", "//! Vendored copy of upstream unicode-width %s, do not edit.\npub fn width(c: char) -> usize { if c.is_ascii() { 1 } else { 2 } }\n" % sv)
    row(f, "eol", "rust", "1.70.0", True, ".tool-versions", eol_product="rust")
    w("cargo/.tool-versions", "rust 1.70.0\n")
    workflow(f, "notes.yml", [("release-drafter/release-drafter", "5.24.0")], "cargo test --workspace")

# 7 composer: no lockfile, vendor/composer/installed.json (Composer 2 format) + path repo, .php-version EOL, laravel EOL, drupal image
def composer():
    f = "composer"; ij = "vendor/composer/installed.json"
    ro = [("nette/utils", row(f, "composer", "nette/utils", "v3.2.9", True, ij)), ("erusev/parsedown", row(f, "composer", "erusev/parsedown", "1.7.3", True, ij, "^1.7.4")),
          ("mustache/mustache", row(f, "composer", "mustache/mustache", "v2.13.0", True, ij)), ("firebase/php-jwt", row(f, "composer", "firebase/php-jwt", "v6.4.0", True, ij)),
          ("guzzlehttp/promises", row(f, "composer", "guzzlehttp/promises", "L", True, ij)), ("laravel/framework", row(f, "composer", "laravel/framework", "v9.52.16", True, ij))]
    ind = [("php-http/discovery", row(f, "composer", "php-http/discovery", "1.17.0", False, ij))]
    row(f, "eol", "laravel", "9.52.16", True, ij, eol_product="laravel")
    row(f, "eol", "php", "7.4.33", True, ".php-version", eol_product="php")
    w("composer/.php-version", "7.4.33\n")
    decl = {"erusev/parsedown": "^1.7.4"}
    c = lambda n, v: decl.get(n, "^" + v.lstrip("v"))
    w("composer/composer.json", jd({"name": "orbit/portal", "require": {"php": ">=7.4", **{n: c(n, v) for n, v in ro}},
        "repositories": [{"type": "path", "url": "../shared"}], "config": {"vendor-dir": "vendor"}}))
    w("composer/" + ij, jd({"packages": [{"name": n, "version": v, "type": "library"} for n, v in ro + ind], "dev": True, "dev-package-names": []}))
    dr = row(f, "docker", "drupal", "9.5.11", True, "docker/Dockerfile", eol_product="drupal")
    w("composer/docker/Dockerfile", "FROM drupal:%s\nCOPY . /opt/drupal/web/modules/custom\n" % dr)
    workflow(f, "php.yml", [("Azure/login", "1.4.7")], "composer install && vendor/bin/phpunit")

# 8 monorepo: yarn berry lock + setup.py service + go.mod with replace/exclude + vendored npm copy + mise.toml ruby EOL + nextcloud image
def mono():
    f = "monorepo"; yl = "apps/portal/yarn.lock"
    n_ = [("ufo", row(f, "npm", "ufo", "1.1.2", True, yl)), ("klona", row(f, "npm", "klona", "2.0.5", True, yl)),
          ("destr", row(f, "npm", "destr", "1.2.2", True, yl, "^2.0.0")), ("defu", row(f, "npm", "defu", "L", True, yl))]
    decl = {"destr": "^2.0.0"}
    w("monorepo/apps/portal/package.json", jd({"name": "orbit-portal", "version": "0.2.0", "packageManager": "yarn@3.6.4", "dependencies": {n: decl.get(n, "^" + v) for n, v in n_}}))
    w("monorepo/" + yl, "# This file is generated by running \"yarn install\" inside your project.\n\n__metadata:\n  version: 6\n  cacheKey: 8\n\n" +
      "".join('"%s@npm:^%s":\n  version: %s\n  resolution: "%s@npm:%s"\n  checksum: %s\n  languageName: node\n  linkType: hard\n\n' % (n, v, v, n, v, hashlib.sha256((n + v).encode()).hexdigest()) for n, v in n_) +
      '"orbit-portal@workspace:.":\n  version: 0.0.0-use.local\n  resolution: "orbit-portal@workspace:."\n  languageName: unknown\n  linkType: soft\n')
    sp = "services/jobs/setup.py"
    p_ = [("croniter", row(f, "pip", "croniter", "1.3.8", True, sp)), ("humanize", row(f, "pip", "humanize", "4.6.0", True, sp)), ("ujson", row(f, "pip", "ujson", "5.7.0", True, sp))]
    w("monorepo/" + sp, 'from setuptools import setup\n\nsetup(\n    name="orbit-jobs",\n    version="0.1.0",\n    install_requires=[\n' + "".join('        "%s==%s",\n' % x for x in p_) + '    ],\n)\n')
    g = "services/relay/go.mod"
    g_ = [("github.com/cespare/xxhash/v2", row(f, "go", "github.com/cespare/xxhash/v2", "v2.2.0", True, g)), ("github.com/mitchellh/go-homedir", row(f, "go", "github.com/mitchellh/go-homedir", "L", True, g))]
    gi = [("github.com/hashicorp/go-cleanhttp", row(f, "go", "github.com/hashicorp/go-cleanhttp", "v0.5.1", False, g))]
    w("monorepo/" + g, "module example.com/orbit/relay\n\ngo 1.20\n\nrequire " + g_[0][0] + " " + g_[0][1] + "\nrequire " + g_[1][0] + " " + g_[1][1] +
      "\nrequire %s %s // indirect\n\nreplace github.com/hashicorp/go-cleanhttp => github.com/hashicorp/go-cleanhttp %s\n\nexclude github.com/mitchellh/go-homedir v1.0.0\n" % (gi[0][0], gi[0][1], gi[0][1]))
    row(f, "eol", "ruby", "3.0.6", True, "mise.toml", eol_product="ruby")
    w("monorepo/mise.toml", '[tools]\nruby = "3.0.6"\n')
    nc = row(f, "docker", "nextcloud", "27.1.4", True, "compose.yaml", eol_product="nextcloud")
    w("monorepo/compose.yaml", "services:\n  files:\n    image: nextcloud:%s\n    ports:\n      - \"8080:80\"\n" % nc)
    workflow(f, "gems.yml", [("ruby/setup-ruby", "1.150.0")], "make test")
    vv = row(f, "npm", "p-defer", "3.0.0", False, "third_party/p-defer/package.json", vendored=True)
    w("monorepo/third_party/p-defer/package.json", jd({"name": "p-defer", "version": vv, "main": "index.js"}))
    w("monorepo/third_party/p-defer/index.js", "/**\n * Vendored copy of upstream p-defer@%s (MIT), do not edit.\n */\nmodule.exports = () => { const d = {}; d.promise = new Promise((a, b) => { d.resolve = a; d.reject = b; }); return d; };\n" % vv)

def check_new():
    """Registry, action and non-runtime image/product names must not appear in sets #1-#5."""
    base = os.path.dirname(HERE)
    used = {r["name"] for t in glob.glob(base + "/truth/*.json") + glob.glob(base + "/set[2-5]/truth/*.json") for r in json.load(open(t))}
    runtime = {"nodejs", "python", "go", "php", "rust", "ruby"}
    mine = {r["name"] for rs in ROWS.values() for r in rs} - runtime
    assert len(used) > 300 and not (mine & used), sorted(mine & used)

if __name__ == "__main__":
    for fn in (npm, pip, go, maven, gradle, cargo, composer, mono):
        fn()
    check_new()
    os.makedirs(os.path.join(HERE, "truth"), exist_ok=True)
    for fx, rs in ROWS.items():
        json.dump(rs, open(os.path.join(HERE, "truth", fx + ".json"), "w"), indent=1)
        print(fx, "rows", len(rs), "outdated", sum(not r["decoy"] for r in rs), "decoy", sum(r["decoy"] for r in rs))
    json.dump(DRIFT, open(os.path.join(HERE, "drift.json"), "w"), indent=1)
