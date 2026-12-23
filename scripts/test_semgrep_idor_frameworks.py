#!/usr/bin/env python3
"""Tests for perun.js.idor-no-identity-framework (templates/semgrep-taint/authz-limits.yml): a NestJS @Param/@Query/@Body value, a
Next.js App Router route parameter or a server action argument that reaches a by-id lookup with no owner check, reported as an INFO
lead. Cleared by an identity read, an identity parameter decorator whose value is used, an ownership assertion, a role guard,
a signature check or a comparison with the record's password.
Fixtures carry `// ruleid:` on the line before each required row; every other line must stay free of the rule. RULES=<dir> checks
another copy of the rules. The live check needs semgrep: it prints SKIP and exits 0 without it, unless REQUIRE_SEMGREP=1, which
fails instead. All names are fictional. Plain asserts."""
# semgrep-live-test
import json, os, re, shutil, subprocess, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RULES = os.environ.get("RULES") or os.path.join(ROOT, ".claude", "skills", "deep-code-review", "templates", "semgrep-taint")
CONFIG = os.path.join(RULES, "authz-limits.yml")
ID = "idor-no-identity-framework"

NEST = '''@Controller('reports')
export class ReportsController {
  @Delete(':id')
  remove(@Param('id') id: string) {
    // ruleid: idor
    return this.prisma.report.delete({ where: { id } });
  }

  @UseGuards(JwtAuthGuard)
  @Get(':id')
  async read(@Param('id', ParseIntPipe) id: number) {
    // ruleid: idor
    return this.prisma.report.findUnique({ where: { id: id } });
  }

  @Patch(':id')
  async unused(@CurrentUser() user: User, @Param('id') id: string, @Body() dto: UpdateDto) {
    // ruleid: idor
    return this.prisma.report.update({ where: { id }, data: dto });
  }

  @Post('open')
  async byBody(@Body() dto) {
    // ruleid: idor
    return this.reports.findById(dto.reportId);
  }

  @Delete('owned/:id')
  async owned(@CurrentUser() user: User, @Param('id') id: string) {
    await this.assertOwner(id, user.id);
    return this.prisma.report.delete({ where: { id } });
  }

  @Delete('used/:id')
  async used(@GetUser() me, @Param('id') id: string) {
    audit(me.id);
    return this.prisma.report.delete({ where: { id } });
  }

  @Delete('assert/:id')
  async asserted(@Param('id') id: string) {
    await assertOwnership(id);
    return this.prisma.report.delete({ where: { id } });
  }

  @Delete('can/:id')
  async allowed(@Param('id') id: string) {
    if (!(await this.abilities.canDelete(id))) throw new ForbiddenException();
    return this.prisma.report.delete({ where: { id } });
  }

  @UseGuards(AdminGuard)
  @Delete('admin/:id')
  admin(@Param('id') id: string) {
    return this.prisma.report.delete({ where: { id } });
  }

  @UseGuards(JwtAuthGuard, RolesGuard)
  @Delete('role/:id')
  role(@Param('id') id: string) {
    return this.prisma.report.delete({ where: { id } });
  }

  @Roles('admin')
  @Delete('roles/:id')
  roles(@Param('id') id: string) {
    return this.prisma.report.delete({ where: { id } });
  }

  @Delete('scoped/:id')
  scoped(@Req() req, @Param('id') id: string) {
    return this.prisma.report.delete({ where: { id, ownerId: req.user.id } });
  }

  @Delete('checked/:id')
  async checked(@Req() req, @Param('id') id: string) {
    const row = await this.prisma.report.findUnique({ where: { id } });
    if (row.ownerId !== req.user.id) throw new ForbiddenException();
    return row;
  }
}

@UseGuards(SuperAdminGuard)
@Controller('admin')
export class AdminController {
  @Delete(':id')
  remove(@Param('id') id: string) {
    return this.prisma.report.delete({ where: { id } });
  }
}
'''

ROUTE = '''import { db } from "@/db";

export async function DELETE(req: Request, { params }) {
  // ruleid: idor
  await db.doc.delete({ where: { id: params.id } });
  return new Response(null, { status: 204 });
}

export async function GET(req: Request, context) {
  const { id } = await context.params;
  // ruleid: idor
  return Response.json(await db.doc.findUnique({ where: { id } }));
}

export const PATCH = async (req: Request, { params }: { params: { id: string } }) => {
  const body = await req.json();
  // ruleid: idor
  return Response.json(await db.doc.update({ where: { id: params.id }, data: body }));
};

export async function PUT(req: Request, { params: { docId } }) {
  // ruleid: idor
  return Response.json(await db.doc.findUnique({ where: { id: docId } }));
}

export async function POST(req: Request, { params }) {
  const session = await getServerSession(authOptions);
  return Response.json(await db.doc.findFirst({ where: { id: params.id } }));
}

export async function HEAD(req: Request, { params }) {
  const supabase = createClient();
  const { data } = await supabase.auth.getUser();
  return Response.json(await db.doc.findUnique({ where: { id: params.id } }));
}

export async function OPTIONS(req: Request, { params }) {
  await requireAdmin();
  return Response.json(await db.doc.findUnique({ where: { id: params.id } }));
}
'''

# the caller proves a secret before or after the lookup: a signed webhook or job, and a password gate
SECRET = '''"use server";
import { db } from "@/db";

export async function completeJob(id: string, rawBody: string, signature: string) {
  await verifyWebhookSignature(rawBody, signature);
  return db.job.findUnique({ where: { id } });
}

export async function openShare(id: string, password: string) {
  const share = await db.share.findUnique({ where: { id } });
  if (share.password !== password) return { error: "Invalid password" };
  return share;
}
'''

ACTIONS = '''"use server";
import { db } from "@/db";

export async function removeDoc(id: string) {
  // ruleid: idor
  await db.doc.delete({ where: { id } });
}

export const wipeDoc = async (formData: FormData) => {
  // ruleid: idor
  await db.doc.delete({ where: { id: formData.get("id") } });
};

export async function removeOwn(id: string) {
  const session = await auth();
  await db.doc.delete({ where: { id, ownerId: session.user.id } });
}

async function helper(id: string) {
  return db.doc.findUnique({ where: { id } });
}
'''

PAGE = '''import { db } from "@/db";

export default function Page() {
  async function del(formData: FormData) {
    "use server";
    // ruleid: idor
    await db.doc.delete({ where: { id: formData.get("id") } });
  }
  return <form action={del} />;
}
'''

PLAIN = '''import { db } from "@/db";

export async function removeDoc(id: string) {
  await db.doc.delete({ where: { id } });
}

export async function load({ params }) {
  return db.doc.findUnique({ where: { id: params.id } });
}
'''

FILES = {"reports.controller.ts": NEST, "route.ts": ROUTE, "actions.ts": ACTIONS, "page.tsx": PAGE, "plain.ts": PLAIN, "secret.ts": SECRET}
WANT = {n: [i + 2 for i, line in enumerate(b.splitlines()) if line.strip() == "// ruleid: idor"] for n, b in FILES.items()}
assert [len(v) for v in WANT.values()] == [4, 4, 2, 1, 0, 0], WANT

m = re.search(rf"^- id: perun\.js\.{ID}\n(.*?)(?=^- id: |\Z)", open(CONFIG).read(), re.S | re.M)
assert m and 'cwe: "CWE-639"' in m.group(1) and "severity: INFO" in m.group(1), "the rule ships as an INFO lead"

if shutil.which("semgrep"):
    with tempfile.TemporaryDirectory() as d:
        for n, b in FILES.items():
            open(os.path.join(d, n), "w").write(b)
        env = dict(os.environ, HOME=d, SEMGREP_USER_HOME=d)
        run = subprocess.run(["semgrep", "--config", CONFIG, "--metrics=off", "--disable-version-check", "--json", "--quiet", "--"] + list(FILES),
                             capture_output=True, text=True, env=env, cwd=d)
        r = json.loads(run.stdout)
    assert not r["errors"], r["errors"]
    got = {n: sorted(x["start"]["line"] for x in r["results"] if x["path"] == n and x["check_id"].endswith(ID)) for n in FILES}
    assert got == WANT, ("got", got, "want", WANT)
    print("semgrep-idor-frameworks: live ok")
elif os.environ.get("REQUIRE_SEMGREP") == "1":
    sys.exit("FAIL: semgrep not installed but REQUIRE_SEMGREP=1, so the live check cannot be skipped")
else:
    print("SKIP: semgrep not installed (offline pins only)")
print("semgrep-idor-frameworks: ok")
