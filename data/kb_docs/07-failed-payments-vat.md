---
id: kb-07
title: "Failed Payments, Retry Schedule, and EU VAT Invoices"
category: "billing"
tags: ["failed-payments", "dunning", "vat", "invoices", "vies"]
escalation_level: "tier-2-conditional"
last_reviewed: "2026-12-01"
applies_to_tiers: ["Pro", "Enterprise"]
estimated_resolution_time: "10-25 minutes"
---

# Failed Payments, Retry Schedule, and EU VAT Invoices

## Overview & Architecture Context

Recurring billing and EU VAT compliance on NordicPulse Cloud (`app.nordicpulse.cloud`) are powered by four EU-hosted services in `europe-north1`. `np-billing-engine` manages the automated dunning workflow whenever a scheduled renewal or seat-proration card charge fails, executing exactly **3 retries over 7 days** (**Day 1**, **Day 3**, and **Day 7** after the initial declined charge). After every failed attempt, `np-mailer-relay` dispatches an alert email to all active Org Admins. If the 3rd retry fails on Day 7, the workspace transitions into a grace/read-only state (`past_due` → `suspended`), keeping historical dashboards viewable while pausing new IoT telemetry ingestion.

Tax calculation and invoice archival are handled separately: `np-tax-validator` verifies customer EU VAT IDs against the European Commission **VIES** database so eligible cross-border EU B2B organizations automatically receive **0% EU reverse-charge VAT**. `np-invoice-ledger` stores immutable sequential PDF invoices (and sequential credit notes for refunds or closed-quarter adjustments) in compliance with EU VAT directives.

| Plan Tier | Monthly / Annual Pricing | API Rate Limit | Support SLA | Billing Method & Dunning | EU VAT Invoices |
|-----------|--------------------------|----------------|-------------|--------------------------|-----------------|
| **Free** | €0/month | 60 req/min | Community / best-effort | No card billed | N/A |
| **Pro** | €99/month or €990/year | 600 req/min | 24h business hours (Mon–Fri, 08:00–18:00 CET/CEST) | Card — **3 retries over 7 days** (Day 1, 3, 7) | Self-serve PDF + VIES |
| **Enterprise** | Custom pricing (MSA) | 5000 req/min | 1h for P1 outages (24/7 on-call) | Card, SEPA Direct Debit, or bank wire | Custom PO / VAT PDF + VIES |

## Prerequisites & Required Permissions

Only an **Admin** can update payment methods, trigger manual retries, edit the EU VAT tax profile, or download PDF invoices. Support agents must **never** request full credit card numbers, CVV codes, or online banking credentials—reference only the `invoice_id` and the **last 4 digits** of the card.

| Role | Update Payment Card & Retry | Edit EU VAT ID / Address | Download PDF Invoices | Dashboard Path |
|------|-----------------------------|--------------------------|-----------------------|----------------|
| **Admin** | Yes | Yes | Yes | `Settings > Billing > Payment Methods`, `Tax & Billing Address`, `Invoices` |
| **Operator** | No | No | No | Hidden (`403 Forbidden` via API) |
| **Viewer** | No | No | No | Hidden (`403 Forbidden` via API) |

## Symptoms & Error Signatures

| UI Error String / Banner | HTTP Status | Internal Code | Probable Cause | Sample Log / JSON Signature |
|--------------------------|-------------|---------------|----------------|-----------------------------|
| "Payment Failed — workspace Past Due. Automatic retry scheduled." | `402 Payment Required` | `E-2041` | Card declined (insufficient funds, expired card, or bank block) | `{"error":"E-2041","retry_attempt":1,"next_retry":"Day 3"}` |
| "Authentication required (3DS / PSD2). Complete payment interactively." | `402 Payment Required` | `E-2042` | EU corporate card rejected off-session recurring charge without 3DS | `{"error":"E-2042","requires_3ds":true}` |
| "All 3 payment retries exhausted. Workspace is in read-only mode." | `403 Forbidden` | `E-2043` | Day 1, Day 3, and Day 7 retries all failed; ingestion paused | `{"error":"E-2043","account_status":"suspended"}` |
| "EU VAT ID validation rejected or VIES temporarily unavailable." | `503 Service Unavailable` / `422` | `E-2044` | Malformed prefix, unregistered VAT ID, or EU VIES portal outage | `{"error":"E-2044","vies_status":"unavailable"}` |
| "Finalized prior-quarter invoice cannot be regenerated in place." | `409 Conflict` | `E-2045` | Closed accounting quarter invoice requires formal credit note | `{"error":"E-2045","queue":"billing-tier2"}` |

### Sample API Error Response (`E-2042`)

```json
{
  "error": {
    "code": "E-2042",
    "message": "Your bank requires interactive 3D Secure (PSD2) authentication to complete this payment.",
    "invoice_id": "inv_2026_12_3904",
    "amount_eur": 99,
    "requires_3ds": true,
    "request_id": "req_5a88d012f9b1",
    "timestamp": "2026-12-22T08:30:19Z"
  }
}
```

### Sample `np-billing-engine` and `np-tax-validator` Log Lines

```text
2026-12-22T08:28:01Z level=WARN service=np-billing-engine event=dunning_retry_failed code=E-2042 org_id=org_1044 invoice_id=inv_2026_12_3904 attempt=2 schedule_day=3 decline_reason=authentication_required
2026-12-22T08:35:12Z level=INFO service=np-billing-engine event=next_retry_scheduled org_id=org_1044 invoice_id=inv_2026_12_3904 attempt=3 schedule_day=7
2026-12-22T09:02:44Z level=INFO service=np-tax-validator event=vies_check vat_id=DE299881744 country=DE status=valid reverse_charge=true
```

## Diagnostic Checklist (Before Making Changes)

Walk through these checks before asking a customer to re-enter card details or escalating:

1. **Verify Admin role and workspace status**: Confirm whether `account_status` is `past_due` (within 7-day dunning) or `suspended` (past Day 7, read-only).
2. **Identify current retry stage**: Check how many of the **3 retries over 7 days** (**Day 1**, **Day 3**, **Day 7**) have already executed and when the next automatic attempt runs.
3. **Check decline code for EU PSD2 / 3DS**: Corporate debit cards in the EU frequently block off-session charges (`E-2042`) even when funds are available.
4. **Confirm card limits and expiry**: Ask the Admin to verify card expiration, international/EU recurring merchant allowance, and spending limit with their bank.
5. **Verify EU VAT ID format**: Confirm a valid two-letter EU country prefix with no spaces or hyphens (examples: `FI12345678`, `DE123456789`, `SE556123456701`).
6. **Check invoice accounting status**: Confirm whether the invoice needing VAT edits is **open/current-cycle** (self-serve **Regenerate Invoice**) or a **finalized prior-quarter** invoice (`E-2045`, requires `billing-tier2`).
7. **Screen for >€200 billing disputes**: Any contested amount exceeding **€200** must escalate immediately to `billing-tier2` (`kb-05` / `kb-12`).

## Step-by-Step Resolution Procedures

### Procedure A (Standard Fix — Update Card, Retry Payment & EU VAT PDF)

1. **Update payment card and settle balance**: Have an Admin open `Settings > Billing > Payment Methods`, replace or re-verify the default card (checking expiry, recurring limits, and 3DS), and click **Retry Payment Now**. If prompted by PSD2/3DS, approve the interactive bank challenge immediately.
2. Verify the red **Past Due** banner clears and workspace status returns to `active` (IoT telemetry ingestion resumes within 60 seconds).
3. **Download EU VAT invoice PDF**: Open `Settings > Billing > Invoices`, locate the billing period, and click **Download PDF**. Verify NordicPulse Cloud's EU VAT ID, itemized plan/seat lines, and tax rate/reverse-charge notation appear.
4. **Add or update EU VAT ID**: Open `Settings > Billing > Tax & Billing Address`, enter the VAT number with its two-letter country prefix (e.g., `DE123456789`), and click **Save & Validate**. `np-tax-validator` verifies the ID via **VIES** and enables 0% EU reverse charge for eligible cross-border B2B accounts.
5. **Regenerate open/current-cycle invoice**: After saving updated tax details, return to `Settings > Billing > Invoices` and click **Regenerate Invoice** next to the open or current-cycle invoice, then download the refreshed PDF.

### Procedure B (Advanced / CLI or API Fix — Dunning Status, Retry & Tax Profile)

An **Admin** using an Admin-scoped API key can inspect retry status, trigger payment retries, update VAT metadata, and retrieve PDF download links.

1. **Check automated dunning schedule and retry count:**

```bash
curl -sS -X GET \
  "https://api.nordicpulse.cloud/v1/orgs/org_1044/billing/dunning" \
  -H "Authorization: Bearer $NP_ADMIN_API_KEY" \
  -H "Accept: application/json"
```

Expected response (`200 OK`):

```json
{
  "org_id": "org_1044",
  "account_status": "past_due",
  "invoice_id": "inv_2026_12_3904",
  "retries_completed": 2,
  "max_retries": 3,
  "retry_schedule_days": [1, 3, 7],
  "next_retry_at": "2026-12-26T08:28:01Z",
  "last_error_code": "E-2042"
}
```

2. **Update and VIES-validate the EU VAT tax profile:**

```bash
curl -sS -X PUT \
  "https://api.nordicpulse.cloud/v1/orgs/org_1044/billing/tax-profile" \
  -H "Authorization: Bearer $NP_ADMIN_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{
    "company_name": "RheinWerk IoT GmbH",
    "vat_id": "DE299881744",
    "country_code": "DE",
    "billing_address": "Industriestrasse 14, 40210 Duesseldorf"
  }'
```

Expected response (`200 OK`):

```json
{
  "vat_id": "DE299881744",
  "vies_status": "valid",
  "reverse_charge_eligible": true,
  "vat_rate_percent": 0,
  "validated_at": "2026-12-22T09:02:44Z"
}
```

3. **Trigger manual retry (or fetch signed invoice PDF URL):**

```bash
curl -sS -X POST \
  "https://api.nordicpulse.cloud/v1/orgs/org_1044/billing/invoices/inv_2026_12_3904/retry" \
  -H "Authorization: Bearer $NP_ADMIN_API_KEY"
```

### Procedure C (Alternative Workaround — Backup Card, VIES Outages & Wire Billing)

1. **Backup card for recurring EU debit failures**: If an issuing bank repeatedly rejects off-session recurring renewals under PSD2/3DS, add a corporate credit card (or virtual recurring card with pre-approved merchant rules) as the default method under `Settings > Billing > Payment Methods`.
2. **Temporary EU VIES outage (`E-2044`)**: The European Commission VIES service experiences brief regional downtime. Wait 2–4 hours and re-click **Save & Validate** before escalating.
3. **Enterprise bank wire / SEPA**: Enterprise customers encountering corporate card procurement limits can contact Account Management to move onto annual SEPA or wire-transfer invoicing.

## Common Edge Cases & Pitfalls

1. **EU PSD2 / Strong Customer Authentication blocks off-session renewals (`E-2042`)**
   - *Root Cause*: Many EU corporate debit cards decline automated background renewals without live 3DS approval.
   - *Exact Fix*: Have the Admin run **Retry Payment Now** inside `Settings > Billing > Payment Methods` to complete the interactive 3DS challenge.
2. **Regional VIES database outage returns "Validation unavailable" (`E-2044`)**
   - *Root Cause*: National EU tax-authority endpoints linked to VIES briefly time out during maintenance windows.
   - *Exact Fix*: Confirm syntax (two-letter prefix, no spaces), retry after 2–4 hours, and escalate to `billing-tier2` only if valid IDs fail outside an outage.
3. **Finalized prior-quarter invoice cannot be overwritten (`E-2045`)**
   - *Root Cause*: EU VAT accounting law forbids altering sealed PDFs from closed quarters.
   - *Exact Fix*: Escalate to `billing-tier2` to issue a formal sequential credit note plus a corrected re-issued invoice.
4. **Domestic vs. cross-border EU VAT reverse charge**
   - *Root Cause*: Customers located in the same EU country as NordicPulse Cloud's billing entity expect 0% reverse charge, which applies only to **cross-border** EU B2B transactions.
   - *Exact Fix*: Explain that domestic customers correctly pay standard local VAT while cross-border VIES-verified EU B2B customers receive 0% reverse charge.
5. **Bank statement shows cleared payment, dashboard still says "Past Due"**
   - *Root Cause*: Delayed bank settlement webhook or manual wire transfer not yet matched to the `invoice_id`.
   - *Exact Fix*: Escalate immediately to `billing-tier2` with the transfer date, EUR amount, and reference code (never full account passwords) to reconcile manually.
6. **Account read-only / IoT ingestion paused after Day 7 (`E-2043`)**
   - *Root Cause*: All **3 retries over 7 days** failed, triggering automatic suspension safeguard.
   - *Exact Fix*: Settle the open invoice via Procedure A—active dashboards remain intact and ingestion resumes automatically within 60 seconds of settlement.

## Customer Communication Templates

### Template 1: Asking Clarifying Questions

> Hello,
>
> I'd be happy to help resolve your payment or EU VAT invoice request. Could you share:
> 1. The **Invoice ID** shown under **Settings > Billing > Invoices**?
> 2. If a payment failed, did your bank show a 3DS/PSD2 prompt or decline reason?
> 3. If updating your EU VAT ID, what exact VAT number (including the two-letter country prefix, e.g., `DE...`, `FI...`, `SE...`) are you entering, and is the invoice from the current open cycle or a closed prior quarter?
>
> Please do **not** send full card numbers or CVV codes.
>
> Best regards,  
> NordicPulse Cloud Support

### Template 2: Confirming Resolution

> Hello,
>
> Everything is now updated! To summarize: [your payment has cleared and your workspace is back to `active` with IoT ingestion resumed / your EU VAT ID has been VIES-validated and your updated PDF invoice is ready under **Settings > Billing > Invoices**].
>
> For future reference, failed card renewals automatically retry **3 times over 7 days** (**Day 1**, **Day 3**, and **Day 7**) before entering read-only mode. Please reach out if finance needs anything else.
>
> Best regards,  
> NordicPulse Cloud Support

## Tier 2 Escalation Runbook

Stop self-serve troubleshooting and escalate immediately to **`billing-tier2`** if **any** of the following hard criteria apply:

- A **valid EU VAT ID** is repeatedly rejected by VIES outside a known EU portal outage (`E-2044`).
- Finance needs a **retroactive VAT credit note or re-issued invoice** for a finalized prior-quarter period (`E-2045`).
- Funds have **settled on the customer's bank statement** while NordicPulse Cloud still displays `past_due` or `suspended`.
- **Any billing dispute exceeds €200** (100% mandatory per `kb-05` and `kb-12`).

### Mandatory Diagnostic Attachment Checklist

- [ ] Organization ID (`org_...`), Customer ID (`CUST-...`), and workspace slug
- [ ] `account_status` (`past_due` / `suspended`) and retries completed (out of 3 over 7 days)
- [ ] Invoice ID (`inv_...`), invoice date, quarter status (open vs. finalized), and EUR amount
- [ ] Card **last 4 digits only** + decline/3DS error code (`E-2041`–`E-2045`)
- [ ] EU VAT ID with country prefix and `vies_status` output (if tax-related)
- [ ] Bank transfer reference / settlement date (if payment cleared externally)
- [ ] `request_id` and UTC timestamp

## Related Internal Guides & Cross-References

- [04-role-permissions.md](./04-role-permissions.md) — Admin permission checks for accessing `Settings > Billing`.
- [05-refund-policy.md](./05-refund-policy.md) — Annual 14-day refund rule, monthly non-refundable rule, and >€200 Billing Tier 2 escalation.
- [06-plan-upgrades-seats.md](./06-plan-upgrades-seats.md) — Prorated seat charges, credits, and plan changes.
- [11-sla-response-times.md](./11-sla-response-times.md) — Response SLAs by plan tier (Free, Pro 24h business hours, Enterprise 1h P1).
- [12-escalation-gdpr-security.md](./12-escalation-gdpr-security.md) — Mandatory escalation rules for >€200 disputes, GDPR requests, security breaches, and legal threats.
