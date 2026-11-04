#!/usr/bin/env python3
"""Generate G5 set #8 (BLIND): 8 fixture repos + truth/*.json + drift.json under this directory.

Same truth schema, "latest" rule and drift convention as sets #2-#7 (see ../snapshot.py, ../run_and_score.py). Every registry package,
action and image name is new versus sets #2-#7 (asserted at the end of the run; language runtimes are unavoidable).
Layouts (none reused from set #7): npm package.json + yarn.lock v1 + .node-version + k8s redis image; pip pip-compile requirements.in/.txt
(hashed) + requirements-dev.txt + runtime.txt + vendored sdist + compose postgres; go single-line require directives (two +incompatible
modules) + vendor/modules.txt; maven single pom with a Spring Boot parent + property-held versions; gradle build.gradle.kts literals +
gradle.properties + kotlin plugin; cargo workspace with [workspace.dependencies] + Cargo.lock + vendored crate + plain rust-toolchain file;
composer composer.json + composer.lock + .php-version; monorepo exact-pin package.json + PEP 621 pyproject + uv.lock + .ruby-version +
vendored npm copy. One workflow per fixture; google-github-actions/auth publishes a bare-major "latest" release (snapshot.py resolves the
highest point tag). Go @latest decides the go truth rows, so +incompatible latest versions appear.
KEV row: maven com.thoughtworks.xstream:xstream carries a "vuln" object (OSV ids from api.osv.dev, KEV CVE from the CISA catalog), fetched
at build time; snapshot.py ignores it. Traps: "fake latest" comments (not in truth). Decoys are pinned at the registry latest at build time.
Hashes are deterministic placeholders.
Needs network. Registry answers are cached under $TMPDIR/g5s8gh (reruns are byte-identical and stay inside the 60/hr GitHub limit).
Run: python3 set8/build.py
"""
import base64, glob, hashlib, http.client, json, os, sys, urllib.request
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import snapshot as S

_get = S.get
def _cached(url, accept="application/json"):
    d = os.path.join(os.environ.get("TMPDIR", "/tmp"), "g5s8gh"); os.makedirs(d, exist_ok=True)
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
            vs = vs + [v for v in S.get("https://proxy.golang.org/%s/@v/list" % name).split() if "+incompatible" in v]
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


# 1 npm: package.json + yarn.lock v1 + .node-version, drift on lilconfig (manifest newer than lock), node EOL, redis image in a k8s manifest
def npm():
    f = "npm"; ip = "yarn.lock"
    dep = [("cli-table3", row(f, "npm", "cli-table3", "0.6.3", True, ip)), ("fdir", row(f, "npm", "fdir", "6.4.5", True, ip)),
           ("radix3", row(f, "npm", "radix3", "1.1.0", True, ip)), ("lilconfig", row(f, "npm", "lilconfig", "3.1.2", True, ip, "^3.1.4")),
           ("es-toolkit", row(f, "npm", "es-toolkit", "L", True, ip))]
    dev = [("remeda", row(f, "npm", "remeda", "2.57.0", True, ip))]
    ind = [("dequal", row(f, "npm", "dequal", "2.0.2", False, ip))]
    decl = {"lilconfig": "^3.1.4"}
    rng = lambda n, v: decl.get(n, "^" + v)
    w("npm/package.json", jd({"name": "acme-relay-cli", "version": "2.4.0", "private": True, "engines": {"node": ">=20"},
                              "dependencies": {n: rng(n, v) for n, v in dep}, "devDependencies": {n: rng(n, v) for n, v in dev}}))
    ent = lambda n, v, r: '%s@%s:\n  version "%s"\n  resolved "https://registry.yarnpkg.com/%s/-/%s-%s.tgz#%s"\n  integrity sha512-%s\n\n' % (n, r, v, n, n, v, hashlib.sha1((n + v).encode()).hexdigest(), ph(n + v))
    w("npm/" + ip, "# THIS IS AN AUTOGENERATED FILE. DO NOT EDIT THIS FILE DIRECTLY.\n# yarn lockfile v1\n\n\n" +
      "".join(ent(n, v, "^" + v) for n, v in sorted(dep + dev + ind)))
    row(f, "eol", "nodejs", "20.11.1", True, ".node-version", eol_product="nodejs")
    w("npm/.node-version", "20.11.1\n")
    rd = row(f, "docker", "redis", "7.0.15", True, "deploy/redis.yaml", eol_product="redis")
    w("npm/deploy/redis.yaml", "# redis:9.9 is a placeholder, not released\napiVersion: apps/v1\nkind: Deployment\nmetadata:\n  name: relay-cache\nspec:\n  replicas: 1\n  selector:\n    matchLabels:\n      app: relay-cache\n  template:\n    metadata:\n      labels:\n        app: relay-cache\n    spec:\n      containers:\n        - name: redis\n          image: redis:%s\n" % rd)
    workflow(f, "format.yml", [("stefanzweifel/git-auto-commit-action", "5.0.1")], "yarn install --frozen-lockfile && yarn format")

# 2 pip: pip-compile requirements.in/.txt (hashed) + dev file + runtime.txt + vendored sdist, drift on dill (.in newer than .txt), python EOL, postgres in compose
def pip():
    f = "pip"; rt = "requirements.txt"
    base = [("tomli-w", row(f, "pip", "tomli-w", "1.0.0", True, rt)), ("cloudpickle", row(f, "pip", "cloudpickle", "3.1.0", True, rt)),
            ("colorlog", row(f, "pip", "colorlog", "6.10.1", True, rt)), ("dill", row(f, "pip", "dill", "0.3.9", True, rt, ">=0.4.0")),
            ("iniconfig", row(f, "pip", "iniconfig", "L", True, rt)), ("portalocker", row(f, "pip", "portalocker", "L", True, rt))]
    dev = [("loguru", row(f, "pip", "loguru", "0.7.1", True, "requirements-dev.txt"))]
    dj = {"dill": ">=0.4.0"}
    w("pip/requirements.in", "".join("%s%s\n" % (n, dj.get(n, "")) for n, v in base) + "# pending: colorlog 99.0\n")
    w("pip/" + rt, "#\n# This file is autogenerated by pip-compile with Python 3.10\n#\n" +
      "".join("%s==%s \\\n    --hash=sha256:%s\n    # via -r requirements.in\n" % (n, v, hashlib.sha256((n + v).encode()).hexdigest()) for n, v in base))
    w("pip/requirements-dev.txt", "-r requirements.txt\n" + "".join("%s==%s\n" % x for x in dev))
    row(f, "eol", "python", "3.10.12", True, "runtime.txt", eol_product="python")
    w("pip/runtime.txt", "python-3.10.12\n")
    pg = row(f, "docker", "postgres", "13.20", True, "docker-compose.yml", eol_product="postgresql")
    w("pip/docker-compose.yml", "services:\n  db:\n    image: postgres:%s\n    environment:\n      POSTGRES_PASSWORD: example\n" % pg)
    sv = row(f, "pip", "nest-asyncio", "1.5.8", False, "third_party/nest_asyncio/PKG-INFO", vendored=True)
    w("pip/third_party/nest_asyncio/PKG-INFO", "Metadata-Version: 2.1\nName: nest-asyncio\nVersion: %s\nLicense: BSD\n" % sv)
    w("pip/third_party/nest_asyncio/nest_asyncio.py", '"""Vendored copy of upstream nest_asyncio %s, do not edit."""\n\ndef apply(loop=None):\n    return loop\n' % sv)
    workflow(f, "coverage.yml", [("codecov/test-results-action", "1.0.1")], "pip install -r requirements-dev.txt && pytest")

# 3 go: single-line require directives, two +incompatible modules, vendor/modules.txt drift on pflag, go EOL
def go():
    f = "go"; m = "go.mod"
    d = [("github.com/patrickmn/go-cache", row(f, "go", "github.com/patrickmn/go-cache", "v1.0.0", True, m)),
         ("github.com/gofrs/uuid", row(f, "go", "github.com/gofrs/uuid", "v3.2.0+incompatible", True, m)),
         ("github.com/fatih/color", row(f, "go", "github.com/fatih/color", "v1.17.0", True, m)),
         ("github.com/pkg/errors", row(f, "go", "github.com/pkg/errors", "v0.8.1", True, m)),
         ("github.com/spf13/pflag", row(f, "go", "github.com/spf13/pflag", "v1.0.8", True, m, "vendor/modules.txt has v1.0.9")),
         ("github.com/martinlindhe/base36", row(f, "go", "github.com/martinlindhe/base36", "v1.0.0", True, m)),
         ("github.com/lib/pq", row(f, "go", "github.com/lib/pq", "L", True, m))]
    ind = [("github.com/oklog/ulid", row(f, "go", "github.com/oklog/ulid", "v1.2.0", False, m))]
    row(f, "eol", "go", "1.22.5", True, "go.mod", eol_product="go")
    w("go/go.mod", "module example.com/acme/relay\n\ngo 1.22.5\n\n" + "".join("require %s %s\n" % x for x in d) + "\n" + "".join("require %s %s // indirect\n" % x for x in ind))
    h = lambda n, v: "h1:" + base64.b64encode(hashlib.sha256((n + v).encode()).digest()).decode()
    w("go/go.sum", "".join("%s %s %s\n%s %s/go.mod %s\n" % (n, v, h(n, v), n, v, h(n, v + "m")) for n, v in sorted(d + ind)))
    mt = {n: ("v1.0.9" if n.endswith("spf13/pflag") else c) for n, c in d + ind}
    w("go/vendor/modules.txt", "".join("# %s %s\n## explicit; go 1.22\n%s\n" % (n, mt[n], n) for n, c in d + ind))
    workflow(f, "deploy.yml", [("google-github-actions/auth", "2.1.8")], "go build ./...")

# 4 maven: single pom, spring-boot parent (EOL), versions in properties, KEV xstream, drift on freemarker (property newer than dependency literal)
def maven():
    f = "maven"; p = "pom.xml"
    x = row(f, "maven", "com.thoughtworks.xstream:xstream", "1.4.17", True, p)
    vuln(f, "Maven", "com.thoughtworks.xstream:xstream", "1.4.17", ["CVE-2021-39144"])
    d = [("org.apache.tika:tika-core", row(f, "maven", "org.apache.tika:tika-core", "2.9.0", True, p)),
         ("org.apache.velocity:velocity-engine-core", row(f, "maven", "org.apache.velocity:velocity-engine-core", "2.3", True, p)),
         ("org.freemarker:freemarker", row(f, "maven", "org.freemarker:freemarker", "2.3.33", True, p, "2.3.34")),
         ("org.thymeleaf:thymeleaf", row(f, "maven", "org.thymeleaf:thymeleaf", "3.1.3.RELEASE", True, p)),
         ("org.apache.curator:curator-framework", row(f, "maven", "org.apache.curator:curator-framework", "5.7.1", True, p)),
         ("com.rabbitmq:amqp-client", row(f, "maven", "com.rabbitmq:amqp-client", "5.35.0", True, p)),
         ("org.mvel:mvel2", row(f, "maven", "org.mvel:mvel2", "L", True, p))]
    sb = row(f, "eol", "spring-boot", "3.3.5", True, p, eol_product="spring-boot")
    dep = lambda n, v: "    <dependency>\n      <groupId>%s</groupId>\n      <artifactId>%s</artifactId>\n      <version>%s</version>\n    </dependency>\n" % (*n.split(":"), v)
    w("maven/pom.xml", '<project xmlns="http://maven.apache.org/POM/4.0.0">\n  <modelVersion>4.0.0</modelVersion>\n  <parent>\n    <groupId>org.springframework.boot</groupId>\n    <artifactId>spring-boot-starter-parent</artifactId>\n    <version>%s</version>\n  </parent>\n'
      '  <groupId>example.com.acme</groupId><artifactId>acme-reports</artifactId><version>1.2.0</version>\n  <properties>\n    <java.version>17</java.version>\n    <freemarker.version>2.3.34</freemarker.version>\n    <!-- the freemarker dependency below pins its own version; upgrade pending: velocity 9.9 -->\n  </properties>\n  <dependencies>\n' % sb
      + dep("com.thoughtworks.xstream:xstream", x) + "".join(dep(n, v) for n, v in d) + '  </dependencies>\n</project>\n')
    w("maven/.mvn/maven.config", "-B\n-ntp\n")
    workflow(f, "sonar.yml", [("sonarsource/sonarcloud-github-action", "3.1.0")], "mvn -B -ntp verify")

# 5 gradle: build.gradle.kts literals + gradle.properties override = drift on avro, kotlin plugin EOL, wrapper properties
def gradle():
    f = "gradle"; k = "build.gradle.kts"
    d = [("com.beust:jcommander", "1.78", None), ("info.picocli:picocli", "4.7.5", None), ("org.commonmark:commonmark", "0.30.1", None),
         ("org.apache.avro:avro", "1.12.0", "gradle.properties avroVersion=1.12.2"), ("com.nimbusds:nimbus-jose-jwt", "10.9", None),
         ("org.owasp.encoder:encoder", "L", None), ("org.objenesis:objenesis", "L", None), ("org.dom4j:dom4j", "2.1.4", None)]
    cur = {n: row(f, "gradle", n, p, True, k, dc) for n, p, dc in d}
    kt = row(f, "eol", "kotlin", "1.9.22", True, k, eol_product="kotlin")
    w("gradle/settings.gradle.kts", 'rootProject.name = "acme-batch"\n')
    w("gradle/" + k, 'plugins {\n    kotlin("jvm") version "%s"\n    application\n}\n\nrepositories {\n    mavenCentral()\n}\n\ndependencies {\n' % kt +
      "".join('    implementation("%s:%s")\n' % (n, v) for n, v in cur.items()) + '    // testImplementation("org.hamcrest:hamcrest:99.0")  unreleased\n}\n')
    w("gradle/gradle.properties", "org.gradle.jvmargs=-Xmx1g\navroVersion=1.12.2\n")
    w("gradle/gradle/wrapper/gradle-wrapper.properties", "distributionBase=GRADLE_USER_HOME\ndistributionPath=wrapper/dists\ndistributionUrl=https\\://services.gradle.org/distributions/gradle-8.14-bin.zip\nzipStoreBase=GRADLE_USER_HOME\nzipStorePath=wrapper/dists\n")
    workflow(f, "build.yml", [("gradle/actions", "3.5.0")], "./gradlew build")

# 6 cargo: workspace with [workspace.dependencies] + Cargo.lock + vendored crate, drift on similar, plain rust-toolchain file EOL
def cargo():
    f = "cargo"; lk = "Cargo.lock"
    d = [("lazy_static", row(f, "cargo", "lazy_static", "1.4.0", True, "Cargo.toml")), ("walkdir", row(f, "cargo", "walkdir", "2.3.3", True, "Cargo.toml")),
         ("heck", row(f, "cargo", "heck", "0.4.1", True, "Cargo.toml")), ("textwrap", row(f, "cargo", "textwrap", "0.16.2", True, "Cargo.toml")),
         ("similar", row(f, "cargo", "similar", "3.1.2", True, lk, "3.2.0")), ("console", row(f, "cargo", "console", "L", True, "Cargo.toml")),
         ("globset", row(f, "cargo", "globset", "L", True, "Cargo.toml"))]
    decl = {"similar": "3.2.0"}
    w("cargo/Cargo.toml", '[workspace]\nmembers = ["crates/core"]\nresolver = "2"\n\n[workspace.dependencies]\n' + "".join('%s = "=%s"\n' % (n, decl.get(n, v)) for n, v in d) + '# next: heck 9.9 after release\n')
    w("cargo/crates/core/Cargo.toml", '[package]\nname = "acme-core"\nversion = "0.2.0"\nedition = "2021"\n\n[dependencies]\n' + "".join("%s.workspace = true\n" % n for n, v in d))
    w("cargo/" + lk, "# This file is automatically @generated by Cargo.\nversion = 3\n\n" +
      "".join('[[package]]\nname = "%s"\nversion = "%s"\nsource = "registry+https://github.com/rust-lang/crates.io-index"\nchecksum = "%s"\n\n' % (n, v, hashlib.sha256((n + v).encode()).hexdigest()) for n, v in d))
    sv = row(f, "cargo", "arc-swap", "1.9.1", False, "vendor/arc-swap/Cargo.toml", vendored=True)
    w("cargo/vendor/arc-swap/Cargo.toml", '[package]\nname = "arc-swap"\nversion = "%s"\nedition = "2018"\nlicense = "MIT OR Apache-2.0"\n' % sv)
    w("cargo/vendor/arc-swap/.cargo-checksum.json", jd({"files": {}, "package": hashlib.sha256(("arc-swap" + sv).encode()).hexdigest()}))
    w("cargo/vendor/arc-swap/src/lib.rs", "//! Vendored copy of upstream arc-swap %s, do not edit.\npub struct ArcSwap;\n" % sv)
    row(f, "eol", "rust", "1.91.0", True, "rust-toolchain", eol_product="rust")
    w("cargo/rust-toolchain", "1.91.0\n")
    workflow(f, "scorecard.yml", [("ossf/scorecard-action", "2.3.1")], "cargo test --locked")

# 7 composer: composer.json + composer.lock + .php-version, drift on dompdf (json newer than lock), php EOL
def composer():
    f = "composer"; lk = "composer.lock"
    ro = [("nikic/php-parser", row(f, "composer", "nikic/php-parser", "v5.4.0", True, lk)), ("predis/predis", row(f, "composer", "predis/predis", "L", True, lk)),
          ("phpoffice/phpspreadsheet", row(f, "composer", "phpoffice/phpspreadsheet", "1.29.0", True, lk)), ("dompdf/dompdf", row(f, "composer", "dompdf/dompdf", "v2.0.4", True, lk, "^3.1.0")),
          ("spatie/array-to-xml", row(f, "composer", "spatie/array-to-xml", "3.1.5", True, lk)), ("webmozart/assert", row(f, "composer", "webmozart/assert", "L", True, lk)),
          ("fruitcake/php-cors", row(f, "composer", "fruitcake/php-cors", "v1.2.0", True, lk))]
    dv = [("doctrine/inflector", row(f, "composer", "doctrine/inflector", "2.0.10", True, lk))]
    pv = row(f, "eol", "php", "8.1.27", True, ".php-version", eol_product="php")
    w("composer/.php-version", pv + "\n")
    decl = {"dompdf/dompdf": "^3.1.0"}
    c = lambda n, v: decl.get(n, "^" + v.lstrip("v"))
    w("composer/composer.json", jd({"name": "acme/ledger-web", "require": {"php": "^8.1", **{n: c(n, v) for n, v in ro}}, "require-dev": {n: c(n, v) for n, v in dv}}))
    pk = lambda xs: [{"name": n, "version": v, "type": "library", "dist": {"type": "zip", "shasum": ""}} for n, v in xs]
    w("composer/" + lk, jd({"_readme": ["This file locks the dependencies of your project to a known state"], "content-hash": hashlib.md5(b"acme-ledger").hexdigest(),
                            "packages": pk(ro), "packages-dev": pk(dv), "platform": {"php": "^8.1"}, "platform-dev": [], "plugin-api-version": "2.6.0"}))
    workflow(f, "php.yml", [("EndBug/add-and-commit", "9.1.4")], "composer install && vendor/bin/phpunit")

# 8 monorepo: exact-pin package.json (no lock) + PEP 621 pyproject + uv.lock, drift on multidict, ruby EOL, vendored npm copy
def mono():
    f = "monorepo"
    n_ = [("sade", row(f, "npm", "sade", "1.7.4", True, "web/package.json")), ("jiti", row(f, "npm", "jiti", "L", True, "web/package.json"))]
    w("monorepo/web/package.json", jd({"name": "@acme/web", "version": "0.9.0", "private": True, "dependencies": dict(n_)}))
    pyl = "services/api/uv.lock"; pyp = "services/api/pyproject.toml"
    p_ = [("yarl", row(f, "pip", "yarl", "1.24.2", True, pyl)), ("multidict", row(f, "pip", "multidict", "7.1.0", True, pyl, ">=7.2.0")),
          ("distlib", row(f, "pip", "distlib", "L", True, pyl))]
    dj = {"multidict": ">=7.2.0"}
    w("monorepo/" + pyp, '[project]\nname = "acme-api"\nversion = "0.1.0"\nrequires-python = ">=3.10"\ndependencies = [\n' + "".join('    "%s%s",\n' % (n, dj.get(n, "==" + v)) for n, v in p_) + "]\n")
    w("monorepo/" + pyl, "version = 1\nrequires-python = \">=3.10\"\n\n" + "".join('[[package]]\nname = "%s"\nversion = "%s"\nsource = { registry = "https://pypi.org/simple" }\n\n' % x for x in p_))
    row(f, "eol", "ruby", "3.1.4", True, ".ruby-version", eol_product="ruby")
    w("monorepo/.ruby-version", "3.1.4\n")
    workflow(f, "edge.yml", [("denoland/setup-deno", "1.5.1")], "npm test --prefix web")
    vv = row(f, "npm", "chalk-template", "1.1.0", False, "third_party/chalk-template/package.json", vendored=True)
    w("monorepo/third_party/chalk-template/package.json", jd({"name": "chalk-template", "version": vv, "main": "index.js"}))
    w("monorepo/third_party/chalk-template/index.js", "/**\n * Vendored copy of upstream chalk-template@%s (MIT), do not edit.\n */\nmodule.exports = (s) => s;\n" % vv)

def check_new():
    """Registry, action and non-runtime image/product names must not appear in sets #2-#7."""
    base = os.path.dirname(HERE)
    used = {r["name"] for t in glob.glob(base + "/truth/*.json") + glob.glob(base + "/set[2-7]/truth/*.json") for r in json.load(open(t))}
    runtime = {"nodejs", "python", "go", "php", "rust", "ruby", "gradle", "redis", "postgres", "kotlin", "spring-boot"}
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
