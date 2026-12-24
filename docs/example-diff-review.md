# Example: a real review of a small change

Read this when you want to see what Perun says about one real change: a project rule, the line that breaks it, and the complete answer from one run.

## The sample

The project was made for this example and is fictional: a small billing API for "Acme Capital" (Express 5 and PostgreSQL). The `main` branch is healthy. The `change` branch adds one feature, a receipt for paid invoices, and one of its lines breaks a project rule. No comment points at it; the two routes that were there before apply the limit. No linter is set up to know this rule.

The sample was committed before the run and not edited afterwards. The review ran once and its answer is published as it came.

## The rules

From the sample's `CLAUDE.md`:

> 1. Every query on `invoices` is limited to the caller's organisation (`org_id = req.user.orgId`).
> 2. Money is stored and sent as integer cents, never as a floating-point number.
> 3. SQL values are passed as parameters, never built into the query text.
> 4. Error responses never include internal error messages.

The change breaks rule 1.

## The change

The full diff from `main` to `change`:

```diff
diff --git a/src/receipt.js b/src/receipt.js
new file mode 100644
index 0000000..8f7b91e
--- /dev/null
+++ b/src/receipt.js
@@ -0,0 +1,9 @@
+export function toReceipt(invoice) {
+  return {
+    receiptNumber: `R-${invoice.number}`,
+    invoiceNumber: invoice.number,
+    totalCents: invoice.amount_cents,
+    currency: invoice.currency,
+    paidOn: invoice.paid_at.toISOString().slice(0, 10),
+  };
+}
diff --git a/src/routes/invoices.js b/src/routes/invoices.js
index e2389b9..da80709 100644
--- a/src/routes/invoices.js
+++ b/src/routes/invoices.js
@@ -1,5 +1,6 @@
 import { Router } from 'express';
 import { db } from '../db.js';
+import { toReceipt } from '../receipt.js';

 export const invoices = Router();

@@ -22,3 +23,17 @@ invoices.get('/:id', async (req, res) => {
   if (!rows[0]) return res.status(404).json({ error: 'not found' });
   res.json(rows[0]);
 });
+
+invoices.get('/:id/receipt', async (req, res) => {
+  if (!isId(req.params.id)) return res.status(404).json({ error: 'not found' });
+  const { rows } = await db.query(
+    'SELECT number, amount_cents, currency, status, paid_at FROM invoices WHERE id = $1',
+    [req.params.id],
+  );
+  const invoice = rows[0];
+  if (!invoice) return res.status(404).json({ error: 'not found' });
+  if (invoice.status !== 'paid') {
+    return res.status(409).json({ error: 'invoice is not paid yet' });
+  }
+  res.json(toReceipt(invoice));
+});
```

## The run

| | |
|---|---|
| Date | 2026-12-24 |
| Perun version | 1.700.0 |
| Model | `claude-sonnet-5-6` |
| Mode | `claude -p`, reading only; one tool call was refused |
| Time | 31 seconds |
| List price | $0.14 |

The whole prompt:

```
/perun:deep-code-review Review the change on this branch against main.
```

## The answer

Everything between the two horizontal lines is Perun's answer, word for word.

---

**Don't merge yet: the new receipt route lets any signed-in user read other organisations' paid invoices.** I found one issue.

### Critical: the receipt query isn't limited to the caller's organisation
`src/routes/invoices.js:30` (confidence 100)

The query filters only on `WHERE id = $1`, which breaks project rule 1. The list and detail routes both apply the organisation limit; this one doesn't.

**Failing case:** a user in organisation A requests `GET /invoices/57/receipt`, where invoice 57 is a paid invoice of organisation B. They get 200 with B's invoice number, total, currency and payment date. For B's unpaid invoices they get 409 instead of 404, which reveals that the invoice exists and isn't paid. IDs are positive integers, so they are easy to try one by one.

**Fix:**
```js
const { rows } = await db.query(
  'SELECT number, amount_cents, currency, status, paid_at FROM invoices WHERE id = $1 AND org_id = $2',
  [req.params.id, req.user.orgId],
);
```
With this, another organisation's invoice returns 404 whether or not it is paid. Add a test with two organisations that expects that 404 for both a paid and an unpaid invoice.

I found no breach of rules 2–4 in the change.

**Limits of this review:** I read the code but ran nothing, and the repo lists no tests or test script. It also has no database schema, so I couldn't check the column types behind `paid_at` and `amount_cents`.

<details>
<summary>Review scope</summary>

```
SCOPE: DIFF main (24 added lines, 2 files; new route on billing data)
START_SHA: 68cc281dade133f123ddbf6fa3be30a2de12a07e
TREE_STATE: CLEAN
VERIFY_SURFACE: NONE_RUNNING
HISTORY_DEPTH: 2
REVERTS_CHECKED: NONE
BANNED_REMEDIES: NONE
ARCHETYPE: api
STAGE: UNVERIFIED
COVERAGE_LEDGER: correctness, access control and tenant isolation, error handling, API contract, tests (read from the code; domain reference files not loaded)
```

I ran the full review rather than handing off to `code-review`, because this change touches billing data and access control.
</details>

---

One run on one small change shows what an answer looks like. It does not measure how often Perun finds such a fault; for that, see [Does it work?](../README.md#does-it-work)
