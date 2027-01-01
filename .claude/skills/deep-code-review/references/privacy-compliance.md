# Privacy, compliance & licensing

Read this when the target touches personal data (names, emails, device/user ids,
location, biometrics, free text that can carry any of those), retention or
deletion, consent, data-subject export/erasure, analytics/telemetry, or ships
third-party code to users. Expands section Q of `SKILL.md`.

Regulatory frameworks are referenced **by name only** (GDPR, UK GDPR, CCPA/CPRA,
HIPAA, COPPA, PIPEDA, LGPD, ePrivacy/cookie rules) — no URLs or article numbers
until verified and logged in `docs/standards-index.md` (skill repo) or
`references/standards-index.md` (post-install); describe the
*engineering* obligation instead of citing an unfetched clause. A review aid, not
legal advice — jurisdiction and scope are owner decisions.

---

## Detection procedure

1. **Inventory personal data, don't assume it.** Grep schemas, migrations, event
   payloads, fixtures, and log statements; build a table of *field → collected
   where → stored where → leaves the system where* (analytics, vendor SDK,
   export file, LLM prompt, error tracker, backup).
2. **For each field ask "why?"** — name the purpose and the code that consumes
   it. A field nothing reads is a **minimization** finding, not just dead code.
3. **Follow one user end to end**: signup → storage → derived tables/caches →
   exports/reports → deletion request. Any hop keeping a copy the deletion path
   doesn't reach is a finding.
4. **Prove the jobs run.** Retention/erasure existing only as a function is not a
   control — find the schedule, its last successful run, its alert.

**Four questions no scan answers.** Try each on one record:
1. What stays after a delete: uploads, notifications, queues, caches? (Row gone, photo still served.)
2. Which other verb or route reaches a forbidden state? (Edit blocked, import sets it.)
3. Which view of the record hides less? (Page masks, export does not.)
4. Does a late answer overwrite a changed state? (Slow callback revives a cancelled order.)
Instead: delete, guard and mask on the shared path; write only if the state is unchanged.

---

## Minimization & purpose limitation

- Collect and persist the minimum: prefer derived values (age band, region) to
  raw ones (birthdate, coordinates), opaque ids to raw identifiers.
- **Purpose limitation as code**: the allowed purpose is a flag or column on the
  record (or on the consent) and every read path checks it. "We only use it for
  X" backed by a doc paragraph alone is advisory (cross-ref `docs-and-dx.md`).
- Secondary uses (model training, enrichment, marketing exports) are their own
  purpose — reuse of data collected for a different one is a design finding until
  the owner confirms scope. Free text and uploads are personal data too.
- **Gate a sensitive derived value at the source — exact stays local, only a
  coarse band crosses a boundary.** For a sensitive derived metric (runway,
  valuation, cash position), compute the **exact** value only in a **local,
  gitignored** cache and emit only a **coarse band** to any shared sheet / export /
  wide surface — and even the band behind an **off-by-default flag** pending
  sign-off. Any code path that writes an exact sensitive derived value to a shared
  or wide surface is the finding (a column deleted after it leaked outside its
  boundary is that fix stated in hindsight). The agent-context sibling — never
  pull the per-row values into a model's context when an aggregate query would do
  — lives in `security-ai-agents.md`.

---

## Cardholder data (PCI) — a distinct regulated category

Payment-card data is not generic PII. **Sensitive Authentication Data (SAD)** — "card verification codes, full track data (from magnetic stripe or equivalent on a chip), PINs, and PIN blocks" — **must never be stored after authorization** (it may be transmitted/processed in-flight, never persisted): an absolute rule, stricter than any retention policy. A diff that adds a column, log line, or error payload carrying a CVV/CVC, track data, or a PIN/PIN block **anywhere post-auth** is the finding, and encryption-at-rest does **not** make it acceptable. Separately, **masking** and **truncation** are different controls for different contexts — masking is "concealing a segment of PAN when displayed or printed" (a *display* control); truncation renders PAN unreadable "when electronically stored, processed, or transmitted" (a *storage* control) — treating them as interchangeable (a masked value persisted as if truncated; a truncated value where a display-masked last-4 was needed) is a finding. (PCI DSS requirement numbers and whether a target is in scope route to counsel / a QSA; this gate flags the code-visible defect.)

## Linkability & re-identification

Minimization limits what you *hold*; **linkability** is a separate axis — whether
what you export, join, or publish can still **single out an individual** even after
pseudonymization or aggregation. Pseudonymous ≠ unlinkable. Whenever a pipeline
emits a minimized / pseudonymized / aggregated dataset, check:

- **Small-cohort singling-out.** An aggregate whose smallest group is a handful of
  people re-identifies them. Report the **actual smallest group size**; never assert
  "anonymous" without one (honest-empty applied to privacy — the *threshold* itself,
  a k-anonymity `k` or a differential-privacy budget, is the owner's call, not this
  gate's).
- **A stable pseudonym / device id reused across purposes, or joinable to another
  dataset, is a linkage key.** The same token in analytics and billing, or a hash of
  an email any holder of the email can recompute, re-links the "anonymized" rows —
  scope / rotate the pseudonym per purpose, and salt-and-keep-server-side a hash a
  third party could brute-force over a small input space. (Healthcare: HIPAA **§164.514(c)** makes this a bright line — a de-identification code must be "not derived from or related to information about the individual" and not otherwise translatable back to them, so a pseudonym like `hash(name + DOB)` fails it outright, being recomputable over a small input space.)
- **A formerly anonymous event stream, back-linked on sign-in to a now-known
  identity, is retroactively de-anonymized in a single call.** The reuse above
  links two *already-known* contexts; the temporal cousin is an analytics
  `identify()` / `alias()` / `setUserId` that attaches a buffer of previously
  *anonymous* events to the person who just authenticated — every earlier action
  becomes attributable, not only future ones. Greppable at those call sites, it
  composes with the pre-consent rule below: an anonymous buffer flushed *with an
  identity attached* after sign-in is the composite defect, not merely a tag that
  fired early.
- **A "derived" field can still be a quasi-identifier in combination.** Age band +
  region + a timestamp can be unique to one person though each field alone looks
  coarse; minimizing each column is not testing the **combination** for uniqueness.

Absent a linkability check, a pseudonymized or aggregated export is a
re-identification finding — the same tier as a raw-identifier leak, one join away.
(NIST Privacy Framework **CT.DP-P "Disassociated Processing"** carves this out as its
own control family — limit observability / linkability, identification, and
inference; LINDDUN's *Linkability* / *Identifiability* threats, named in
`appsec-design.md`, are the threat-model side. This gate measures and surfaces; a
legal adequacy / anonymity determination routes to counsel.)

---

## Retention, DSAR & erasure

- Every personal-data store has a **stated retention period**, a job enforcing
  it, and a way to see the job ran (last-run metric/alert — cross-ref
  `observability.md`). Retention "by policy doc" with no deleting code is a
  finding.
- **Access/export (DSAR) and erasure requests have a clock.** Look for the intake
  path, a request record with `received_at` / `completed_at`, and a bounded SLA
  something actually tracks. No timestamps → no proof of compliance.
- **Erasure must reach every copy**: replicas, search indexes, caches, warehouse
  tables, object storage, queues/dead-letters, logs, error-tracker events, vendor
  systems, backups. Where a backup can't be surgically edited, the control is a
  bounded backup-retention window plus re-erase on restore — say that explicitly
  rather than claiming full deletion.
- The erasure path must be idempotent and re-runnable; prefer soft-delete +
  suppression + a hard-delete job over an immediate delete that orphans rows.
  **Suppression is enforced once, at the export/publish boundary** — the single
  place every consumer passes through. Per-consumer re-implementation is both a
  compliance and a duplication finding (cross-ref `data-quality.md`).
- **Deletion is not the only data-subject right that must walk that copy-set.**
  Two further interventions are as greppable as a missed delete:
  - **A corrected value left stale downstream.** A fixed email or name must reach
    every copy the erasure bullet names; a search index, warehouse table or vendor
    profile still re-exporting the old value is the same walk for an *update*.
  - **A "keep it, stop using it" freeze.** A schema whose only subject-state lever
    is `deleted_at` cannot express "hold the data but exclude it from processing":
    soft-delete makes the row *gone*, not *frozen*, so it also disappears from the
    one purpose still permitted. This is the purpose-limitation flag above flipped
    to *exclude-all-but-one*, enforced at the same single suppression boundary — not
    a second, per-right enforcement site.
  (LINDDUN groups both under *Unawareness & Unintervenability*.)

**Grep leads:** `deleted_at` with no job acting on it; `suppress`/`optout`/
`do_not_contact` used in one exporter but not another; a `retention` constant
referenced nowhere; no scheduled task issuing a delete at all; `deleted_at` as the
*only* subject-state lever, with no separate freeze/restrict flag; a corrected
value written to the primary row but to none of the copies the erasure walk covers.

## Cross-border data transfer & residency — a distinct reviewable surface

Where personal data is allowed to live, geographically, is a product decision —
recorded as a data-residency option (default region, region pinning, the named
transfer mechanism) in `privacy-by-design.md` §5. This section is the code/config
check that what is actually deployed honors that promise. It is a distinct axis
from minimization (what you hold) and from the erasure discipline above (whether
a copy is gone) — here the question is where a copy sits.

- **Check the promise against where data actually lands, not against the
  contract or the marketing page.** A region selector with a default or fallback
  outside the promised boundary, or a cross-region replica/backup that exists
  outside it, is the finding — independent of whether a legal transfer mechanism
  covers it. This generalizes the multi-tenancy isolation check's residency
  clause (`domain-t.md`: a tenant promised its own encryption key or
  data residency that a shared-pool default silently violates) beyond the
  tenant case — the same promise-vs-actual check applies to every stated
  residency commitment, tenant-scoped or not.
- **Backups, logs, and analytics/CDC sinks are their own residency surface,
  separate from primary storage.** The copy-set the erasure check above
  enumerates — replicas through backups — is where residency drifts too: a
  correctly region-pinned primary database paired with a backup target, a
  change-data-capture (CDC) stream, or an analytics sink that replicates to a
  default or different region is the common gap, invisible from reading the
  primary's own config. Verify actual placement in the infra config itself — a
  Terraform/IaC bucket or replica resource's region and replication attributes
  sit alongside the public-access and encryption settings already checked in
  `infra-iac-containers.md`'s Terraform/IaC section.
- **Every third-party subprocessor receiving personal data has its own
  processing region.** A SaaS vendor, an LLM API, or an analytics tool already
  flagged as a data export below (Analytics, telemetry & third-party SDKs) can
  process it wherever its own infrastructure runs; check where, not only
  whether a processing agreement exists.
- **A named transfer mechanism is a documentation check here, not a legal
  determination.** GDPR devotes a dedicated chapter to transfers
  outside the EU/EEA, naming mechanisms: an adequacy decision, appropriate
  safeguards such as standard contractual clauses, and binding corporate rules.
  Flag the presence or absence of a **named mechanism** in the transfer's
  documentation; never assert which one applies to a given transfer or that it
  is sufficient — that call routes to counsel (cross-ref `privacy-by-design.md`
  §5, which records the mechanism as a decision to make, not a code check to
  pass).

---

## Consent & lawful basis

- Consent (or the alternative basis, e.g. legitimate interest) is **recorded per
  purpose** with a timestamp, notice version, and subject id — a single boolean
  `consented` cannot answer "to what, and when?" Withdrawal is as easy as
  granting and takes effect on the **next** read (check caches/materialized
  audiences that keep serving a withdrawn user).
- Non-essential analytics/marketing tags must not fire before consent where the
  regime requires it — verify *load order* in the actual page/bundle, not intent
  in a config file.
- **Children / age gates**, if the product plausibly reaches minors: is there an
  age signal, does it gate collection and personalization, and is it
  server-enforced rather than a dismissible client dialog?
- **Global Privacy Control (GPC) universal opt-out**, if the product sells or
  shares personal data or serves cross-context targeted ads: does the code read the
  **`Sec-GPC: 1`** request header (and/or `navigator.globalPrivacyControl === true`)
  and act on it as a do-not-sell/share opt-out? A greppable check — is the signal
  read at all, and does an opt-out path honor it? W3C GPC is "a mechanism for
  expressing a person's general universal preference for a do-not-sell-or-share
  interaction" (it does not cover deletion or same-context use). Whether GPC is
  *legally binding* for a given product is jurisdiction-specific (several US states
  recognize it) — **route the legal-obligation question to counsel / `business-ops`**;
  the *code* check (does the app read and act on the signal) is the concrete review
  item.

---

## Committable artifacts (PRs, docs, fixtures)

A review that only greps runtime logs will miss the leak that already shipped:
identifiers in **commits, PR titles/bodies, docs, fixtures, comments**. If the
repo states a privacy gate (no real names, no agent-instance names, no personal
workflow in new commits), treat a violation as a **Q finding**, not a style nit.
Fixtures: `uid-test` / invented names. Protocols key on tenant/uid, never a
display name. Cross-ref ASI07 (audience) in `security-ai-agents.md`.

## Analytics, telemetry & third-party SDKs

- **Allow-list, not deny-list**: events carry only explicitly permitted
  properties; a generic `track(event, {...props})` forwarding arbitrary objects
  will eventually ship PII. Redact at the emitter, not the dashboard. No
  identifiers or free text in URLs/referrers/screen names sent to vendors; no
  session-replay of forms with personal data unless masked.
- Every third-party SDK, pixel, error tracker, and LLM/vendor API is a data
  export — list them, note what leaves, and flag the ones with no documented
  processing agreement (the decision is the owner's). PII in logs/traces:
  `observability.md` and A09 of `security-appsec.md`.

---

## Dependency licenses & attribution

- Copyleft bites differently for **distributed** code (binaries/bundles, public
  packages, client-side JS) than for a server-only service — state the
  distribution assumption in the finding.
- Check for a license inventory (`license-checker`, `pip-licenses`, `cargo-deny`,
  SBOM) and an allowed-license policy enforced in CI; flag strong-copyleft
  (GPL/AGPL) or unlicensed dependencies in a permissive project, and missing
  NOTICE/attribution where required. The project's own LICENSE must not
  contradict its dependencies (cross-ref `docs-and-dx.md`).

---

**🚩 red flags**: fields collected with no reader; retention policy with no job;
erasure that misses indexes/caches/warehouse/vendors; a correction or
processing-restriction that reaches only the primary row, or a `deleted_at`-only
schema with no freeze lever; DSAR with no timestamps or SLA; suppression
re-implemented per consumer; a region selector defaulting or falling back
outside the promised residency boundary; a backup, CDC, or analytics sink
replicating PII to a region the primary never uses; a subprocessor with no
documented processing region or transfer mechanism; boolean consent with no
purpose or version; tags firing pre-consent; `identify()`/`alias()` back-linking
a pre-login anonymous stream to a known identity; `track(event, props)`
passthrough; PII in analytics ids or URLs; vendor SDK with no data-flow note;
GPL/AGPL or unlicensed dependency in a distributed permissive project; a
compliance claim no code enforces.
