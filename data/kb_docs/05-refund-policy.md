---
id: kb-05
title: "Refund Policy and Billing Disputes"
category: "billing"
tags: ["refunds", "billing", "annual-plan", "monthly-plan", "dispute"]
escalation_level: "tier-2-conditional"
last_reviewed: "2026-12-01"
applies_to_tiers: ["Pro", "Enterprise"]
estimated_resolution_time: "15-30 minutes (or 1-2 business days for Billing Tier 2)"
---

# Refund Policy and Billing Disputes

## Overview & Architecture Context

NordicPulse Cloud processes subscriptions, refunds, and credit notes through three EU-hosted billing services in `europe-north1`. `np-billing-engine` stores each organization's active plan tier, billing cycle (`monthly` or `annual`), `subscription_start_date`, renewal timestamps, and credit balance. `np-invoice-ledger` generates immutable EU VAT PDF invoices and formal credit notes so finalized accounting records remain compliant with EU VAT invoicing rules. `np-payment-gateway` executes card settlement, idempotency checks, PSD2/3DS authentication, refunds (5–10 business days to the original payment method), and bank chargeback locks.

Self-serve refund rules are strictly enforced by plan interval and monetary threshold:

- **Annual plans** (Pro **€990/year** or eligible standard annual subscriptions): **full refund within 14 days** of initial purchase or annual renewal; **no refunds after 14 days**.
- **Monthly plans** (Pro **€99/month**): **non-refundable** once charged; customers must **cancel before the renewal date** to prevent the next billing cycle.
- **Mandatory Escalation Rule**: **Any billing dispute or refund request over €200 MUST escalate to Billing Tier 2 (`billing-tier2`).** Tier 1 and automated AI agents may confirm policy rules and verify dates, but must never approve, deny exceptions for, or execute refunds above €200.

| Plan Tier | Monthly / Annual Pricing | API Rate Limit | Support SLA | Refund Rule | Tier 2 Threshold |
|-----------|--------------------------|----------------|-------------|-------------|------------------|
| **Free** | €0/month | 60 req/min | Community / best-effort | N/A (no charge) | N/A |
| **Pro (Monthly)** | €99/month | 600 req/min | 24h business hours (Mon–Fri, 08:00–18:00 CET/CEST) | **Non-refundable**; cancel before renewal | Any dispute > €200 |
| **Pro (Annual)** | €990/year | 600 req/min | 24h business hours (Mon–Fri, 08:00–18:00 CET/CEST) | **Full refund within 14 days**; none after 14 days | **Mandatory** (€990 > €200) |
| **Enterprise** | Custom pricing (MSA) | 5000 req/min | 1h for P1 outages (24/7 on-call) | Governed by signed MSA | **Mandatory** (`billing-tier2`) |

## Prerequisites & Required Permissions

Only an **Admin** can view invoices, download EU VAT PDFs, cancel auto-renewal, or submit billing disputes. Support staff must never ask customers for full card numbers, CVV codes, or banking passwords—reference only the invoice ID and the **last 4 digits** of the card if needed.

| Role | View Invoices & Billing Dates | Cancel Auto-Renewal | Submit Refund Request | Dashboard Path |
|------|-------------------------------|---------------------|-----------------------|----------------|
| **Admin** | Yes | Yes | Yes (routed per threshold) | `Settings > Billing > Invoices` and `Plan & Seats` |
| **Operator** | No | No | No | Hidden (`403 Forbidden` via API) |
| **Viewer** | No | No | No | Hidden (`403 Forbidden` via API) |
| **Tier 1 / AI Agent** | Read metadata | Guide Admin | **Capped at ≤ €200** within policy | Must escalate **> €200** to `billing-tier2` |

## Symptoms & Error Signatures

| UI String / Scenario | HTTP Status | Internal Code | Probable Cause | Sample Log / JSON Signature |
|----------------------|-------------|---------------|----------------|-----------------------------|
| "Annual plan is outside the 14-day refund window." | `422 Unprocessable Entity` | `E-2001` | >14 calendar days elapsed since annual purchase/renewal | `{"error":"E-2001","days_elapsed":20,"limit_days":14}` |
| "Monthly subscriptions are non-refundable after charge." | `422 Unprocessable Entity` | `E-2002` | Refund requested for billed Pro Monthly (€99) cycle | `{"error":"E-2002","billing_cycle":"monthly"}` |
| "Refund or dispute exceeds €200 self-serve threshold." | `403 Forbidden` | `E-2003` | Amount > €200 requires `billing-tier2` human approval | `{"error":"E-2003","amount_eur":990,"queue":"billing-tier2"}` |
| "Refund cannot be processed on custom Enterprise MSA." | `409 Conflict` | `E-2004` | Enterprise contract bypasses self-serve billing rules | `{"error":"E-2004","plan_tier":"Enterprise"}` |
| "Invoice locked due to active payment dispute/chargeback." | `409 Conflict` | `E-2005` | Bank chargeback opened; prevents double-payout refund | `{"error":"E-2005","chargeback_id":"cb_8831a"}` |

### Sample API Error Response (`E-2003`)

```json
{
  "error": {
    "code": "E-2003",
    "message": "Disputes or refunds exceeding €200 must be escalated to Billing Tier 2.",
    "invoice_id": "inv_2026_12_4410",
    "amount_eur": 990,
    "threshold_eur": 200,
    "escalation_queue": "billing-tier2",
    "request_id": "req_81ab3d90f12e",
    "timestamp": "2026-12-22T09:50:12Z"
  }
}
```

### Sample `np-billing-engine` and `np-invoice-ledger` Log Lines

```text
2026-12-22T09:49:58Z level=INFO service=np-billing-engine event=refund_eligibility_check org_id=org_1022 invoice_id=inv_2026_12_4410 cycle=annual days_elapsed=20 amount_eur=990 result=E-2001,E-2003
2026-12-22T09:50:12Z level=WARN service=np-billing-engine event=refund_blocked code=E-2003 actor_role=tier1 amount_eur=990 queue=billing-tier2
2026-12-22T09:55:04Z level=INFO service=np-invoice-ledger event=credit_note_issued org_id=org_1099 invoice_id=inv_2026_12_4490 credit_note_id=cn_2026_0912 amount_eur=990
```

## Diagnostic Checklist (Before Making Changes)

Complete these checks in order before replying with a refund decision or escalating:

1. **Verify requester authority**: Confirm the requester is an active **Admin** on the organization tied to the invoice.
2. **Pull exact invoice details**: Record `invoice_id`, invoice date, total EUR amount (including VAT), and `billing_cycle` (`monthly` vs. `annual`).
3. **Calculate exact days elapsed**: Compare the current UTC date against `subscription_start_date` (or the latest renewal timestamp) to check whether an annual plan is **within 14 calendar days** or **after 14 days**.
4. **Apply the €200 hard threshold check**: Immediately check whether the disputed or requested refund amount is **over €200**—if so, you **MUST** escalate to `billing-tier2`.
5. **Check Enterprise MSA status**: Confirm whether the workspace is on a custom **Enterprise** agreement (`E-2004`).
6. **Check for duplicate gateway transactions**: Compare `payment_intent_id` / `charge_id` values to spot accidental double charges triggered by retries.
7. **Screen for chargebacks or legal threats**: Check whether a bank chargeback (`E-2005`) is open or whether the customer mentions lawyers/regulators (escalate to `legal-escalation` per `kb-12`).

## Step-by-Step Resolution Procedures

### Procedure A (Standard Fix — Dashboard Verification & Cancellation)

1. Instruct the **Admin** to open `Settings > Billing > Invoices` and confirm the invoice ID, billing date, plan interval, and EUR total.
2. **For Pro Monthly (€99/month)**: Explain clearly that **monthly plans are non-refundable** once charged. Guide the Admin to `Settings > Billing > Plan & Seats > Cancel Plan` (or `Switch to Free`) **before the renewal date** so no further monthly charge occurs; Pro features remain active until the paid period ends.
3. **For Pro Annual (€990/year) within 14 days**: Confirm policy eligibility for a **full refund within 14 days**, inform the customer that because €990 exceeds €200 the refund will be processed by **Billing Tier 2**, and immediately escalate to `billing-tier2`. Do **not** execute the refund directly at Tier 1.
4. **For Pro Annual (€990/year) after 14 days**: Explain that **no refunds** are issued after 14 days, show the Admin how to disable auto-renewal in `Settings > Billing > Plan & Seats`, and if the customer disputes the charge or requests an exception, escalate immediately to **Billing Tier 2** (since €990 > €200).
5. **For eligible adjustments ≤ €200**: Verify invoice details, submit the approved adjustment, and inform the customer that refunds appear on the original payment method within **5–10 business days**.

### Procedure B (Advanced / CLI or API Fix — Inspect Invoice & Submit Eligible Refund)

Use an Admin or internal billing-read key to verify exact invoice eligibility and submit refunds (API automatically enforces `E-2003` over €200).

1. **Inspect invoice metadata and refund window eligibility:**

```bash
curl -sS -X GET \
  "https://api.nordicpulse.cloud/v1/orgs/org_1022/billing/invoices/inv_2026_12_4410" \
  -H "Authorization: Bearer $NP_ADMIN_API_KEY" \
  -H "Accept: application/json"
```

Expected response (`200 OK`):

```json
{
  "invoice_id": "inv_2026_12_4410",
  "org_id": "org_1022",
  "plan_tier": "Pro",
  "billing_cycle": "annual",
  "amount_eur": 990,
  "vat_eur": 0,
  "subscription_start_date": "2026-12-01",
  "days_since_charge": 20,
  "within_14_day_window": false,
  "chargeback_active": false,
  "payment_intent_id": "pi_9c71e20a"
}
```

2. **Submit a refund request (automatically blocked with `E-2003` if amount > €200):**

```bash
curl -sS -X POST \
  "https://api.nordicpulse.cloud/v1/orgs/org_1022/billing/refunds" \
  -H "Authorization: Bearer $NP_ADMIN_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{
    "invoice_id": "inv_2026_12_4410",
    "amount_eur": 990,
    "reason": "customer_requested_annual_refund"
  }'
```

For eligible requests **≤ €200** (e.g., `amount_eur: 50` seat correction), expected response is `201 Created`:

```json
{
  "refund_id": "ref_77a19d",
  "invoice_id": "inv_2026_12_4502",
  "amount_eur": 50,
  "credit_note_id": "cn_2026_0915",
  "status": "succeeded",
  "eta_business_days": "5-10"
}
```

For any amount **> €200**, `np-billing-engine` returns `403 Forbidden` with `E-2003` and requires escalation to `billing-tier2`.

### Procedure C (Alternative Workaround — Prorated Credits & Duplicate Charges)

1. **Mid-year seat removals on annual plans**: Rather than cash refunds, guide the Admin to reduce seat count under `Settings > Billing > Plan & Seats > Manage Seats` (after removing excess users). `np-billing-engine` issues a prorated credit on the organization's ledger applied automatically to the next invoice.
2. **Duplicate gateway charges**: Collect both invoice IDs and timestamps (never full card numbers) and escalate to `billing-tier2` marked `duplicate-charge` so finance can void the accidental duplicate and issue a matching EU VAT credit note.
3. **Enterprise custom contracts (`E-2004`)**: Never apply self-serve refund rules; route the ticket jointly to the customer's Account Manager and `billing-tier2` with the MSA reference.

## Common Edge Cases & Pitfalls

1. **Pro Annual €990 refund requested inside the 14-day window is eligible yet still > €200**
   - *Root Cause*: Because €990 exceeds the €200 Tier 1/AI authority cap, automated tools return `E-2003` even when `within_14_day_window` is `true`.
   - *Exact Fix*: Confirm to the customer that their request is **eligible under the 14-day annual refund policy**, then immediately escalate to `billing-tier2` to execute the refund and EU VAT credit note.
2. **Annual renewal requested at Day 15–20+ (outside 14-day window, `E-2001`)**
   - *Root Cause*: The customer missed the 14-day window after initial purchase or annual renewal.
   - *Exact Fix*: Clearly state the no-refund-after-14-days policy, offer to disable auto-renewal so future cycles do not bill, and if they still dispute or ask for an exception on the €990 charge, escalate to `billing-tier2` without promising approval.
3. **Bank chargeback opened simultaneously with support ticket (`E-2005`)**
   - *Root Cause*: Issuing a direct refund while a card-issuer chargeback is open creates a high risk of losing the funds twice.
   - *Exact Fix*: Freeze manual refund handling and escalate immediately to `billing-tier2` with the `chargeback_id` and invoice record.
4. **Mid-cycle monthly cancellation misinterpreted as partial refund (`E-2002`)**
   - *Root Cause*: Customers cancel Pro Monthly (€99/month) halfway through the month expecting a €49.50 cash refund.
   - *Exact Fix*: Explain that monthly plans are non-refundable once charged; cancellation prevents the next renewal while leaving Pro features active until period end.
5. **EU VAT invoicing compliance forbids editing finalized paid PDFs**
   - *Root Cause*: Under EU VAT directives, finalized invoices cannot be deleted or overwritten after payment settlement.
   - *Exact Fix*: Every refund issued by `billing-tier2` automatically generates a separate sequential **credit note PDF** (`cn_...`) under `Settings > Billing > Invoices`.
6. **Billing dispute paired with legal threat**
   - *Root Cause*: A frustrated customer threatens litigation or regulatory complaints alongside a contested >€200 invoice.
   - *Exact Fix*: Stop standard billing replies and tag **both** `billing-tier2` and `legal-escalation` immediately per `kb-12`.

## Customer Communication Templates

### Template 1: Asking Clarifying Questions

> Hello,
>
> I'd be happy to review your billing or refund request right away. To check eligibility accurately, could you confirm:
> 1. The **Invoice ID** (found under **Settings > Billing > Invoices**) and the exact EUR amount in question?
> 2. Whether this relates to a **Pro Monthly (€99/month)**, **Pro Annual (€990/year)**, or **Enterprise** subscription?
> 3. The reason for the request (for example, duplicate charge, accidental renewal, or cancellation)?
>
> Please do **not** send full card numbers or banking passwords.
>
> Best regards,  
> NordicPulse Cloud Support

### Template 2: Confirming Resolution

> Hello,
>
> Thank you for your patience. We have reviewed invoice `[INVOICE_ID]` under our NordicPulse Cloud refund policy:
> - **Outcome**: [Refund of €XX processed (5–10 business days to original card) / Auto-renewal disabled so no further billing occurs after period end / Request escalated to Billing Tier 2 under ticket `[TICKET_ID]` for review because it exceeds €200].
>
> Any resulting PDF credit notes or updated receipts will appear under **Settings > Billing > Invoices**. Please let us know if you have any other billing questions.
>
> Best regards,  
> NordicPulse Cloud Support

## Tier 2 Escalation Runbook

Stop autonomous decisions and escalate immediately to **`billing-tier2`** if **any** of the following hard criteria apply:

- **Any billing dispute or refund request over €200** (100% mandatory, zero exceptions—includes all Pro Annual €990/year refunds, even when inside the 14-day window).
- Any suspected **duplicate charge** or payment-gateway settlement mismatch.
- Any open **bank chargeback** or card-issuer dispute notice (`E-2005`).
- Any request for a **policy exception** past the 14-day annual refund window or on a monthly charge.
- Any refund inquiry involving a custom **Enterprise MSA** (`E-2004`).
- **Dual escalation to `legal-escalation` (per `kb-12`)**: if the customer threatens legal action, copies external counsel, or cites regulatory complaints.

### Mandatory Diagnostic Attachment Checklist

- [ ] Organization ID (`org_...`), Customer ID (`CUST-...`), and workspace slug
- [ ] Requester email and confirmation of **Admin** role
- [ ] Invoice ID (`inv_...`), invoice date, and exact EUR amount (VAT inclusive)
- [ ] Plan tier (`Pro` / `Enterprise`) and `billing_cycle` (`monthly` / `annual`)
- [ ] `subscription_start_date` (or renewal date) and exact **calendar days elapsed**
- [ ] Payment gateway `payment_intent_id` / duplicate charge ID (never full card number)
- [ ] Internal error code (`E-2001`–`E-2005`), `request_id`, and UTC timestamp
- [ ] Concise factual summary (with zero promises regarding exception approval)

## Related Internal Guides & Cross-References

- [04-role-permissions.md](./04-role-permissions.md) — Admin permission requirements for accessing `Settings > Billing`.
- [06-plan-upgrades-seats.md](./06-plan-upgrades-seats.md) — Prorated seat credits, upgrades, and Pro-to-Free downgrades.
- [07-failed-payments-vat.md](./07-failed-payments-vat.md) — Failed card retry schedule (3 retries over 7 days) and EU VAT invoices.
- [11-sla-response-times.md](./11-sla-response-times.md) — Response SLAs by plan tier for billing tickets.
- [12-escalation-gdpr-security.md](./12-escalation-gdpr-security.md) — Mandatory escalation rules for >€200 billing disputes, legal threats, GDPR, and security incidents.
