---
id: kb-06
title: "Plan Upgrades, Seat Management, and Downgrades"
category: "billing"
tags: ["upgrades", "downgrades", "seats", "proration", "billing"]
escalation_level: "tier-2-conditional"
last_reviewed: "2026-12-01"
applies_to_tiers: ["Free", "Pro", "Enterprise"]
estimated_resolution_time: "10-25 minutes"
---

# Plan Upgrades, Seat Management, and Downgrades

## Overview & Architecture Context

Subscription lifecycle changes on NordicPulse Cloud (`app.nordicpulse.cloud`) are orchestrated by `np-billing-engine` (running in `europe-north1`), which maintains plan tier, billing cycle (`monthly` or `annual`), purchased seat quantity, renewal timestamps, and each organization's prorated credit ledger. Whenever a plan changes, `np-entitlement-sync` pushes updated quotas—such as API rate limits (**60**, **600**, or **5000 req/min**), retention windows, and SAML 2.0 SSO eligibility—to `np-policy-engine` within 30 seconds. Financial artifacts are recorded by `np-invoice-ledger`, and off-session proration charges are settled by `np-payment-gateway`.

Seat changes use **daily proration**:
- **Adding seats** charges immediately for the exact fraction of days remaining in the current billing period (`(days_remaining / days_in_period) × seat_price × seats_added`).
- **Removing seats** never triggers an automatic cash refund; instead, `np-billing-engine` calculates the unused portion and posts a **prorated credit** to the organization's ledger, automatically offsetting the next renewal invoice or future seat additions.
- **Downgrading Pro to Free** is scheduled for the **end of the current billing period**, never mid-cycle, so paid features remain intact until the period expires.

| Plan Tier | Monthly / Annual Pricing | Additional Seat Pricing | API Rate Limit | Support SLA | Data Retention & SSO |
|-----------|--------------------------|-------------------------|----------------|-------------|----------------------|
| **Free** | €0/month | Included up to Free cap | 60 req/min | Community / best-effort | 30-day retention; no SSO |
| **Pro** | €99/month or €990/year | €25/seat/month or €250/seat/year | 600 req/min | 24h business hours (Mon–Fri, 08:00–18:00 CET/CEST) | 1-year retention; no SSO |
| **Enterprise** | Custom pricing (MSA) | Negotiated per MSA | 5000 req/min | 1h for P1 outages (24/7 on-call) | Custom retention; SAML 2.0 SSO |

## Prerequisites & Required Permissions

Only an **Admin** can upgrade/downgrade plans, modify seat counts, or update payment cards. Verify the user's role under `Settings > Organization > Users` before walking through changes.

| Role | Upgrade / Downgrade Plan | Add / Remove Seats | Deactivate Users | Dashboard Path |
|------|--------------------------|--------------------|------------------|----------------|
| **Admin** | Yes (Free ↔ Pro) | Yes | Yes | `Settings > Billing > Plan & Seats` and `Settings > Organization > Users` |
| **Operator** | No | No | No | Hidden (`403 Forbidden` via API) |
| **Viewer** | No | No | No | Hidden (`403 Forbidden` via API) |

## Symptoms & Error Signatures

| UI Error String / Symptom | HTTP Status | Internal Code | Probable Cause | Sample Log / JSON Signature |
|---------------------------|-------------|---------------|----------------|-----------------------------|
| "No available seats. Increase your seat limit to invite users." | `409 Conflict` | `E-2021` | Active + invited users equal purchased `seat_count` | `{"error":"E-2021","active_users":5,"seat_count":5}` |
| "Cannot reduce seats below active user count." | `409 Conflict` | `E-2022` | Admin lowered seat quantity before removing/deactivating users | `{"error":"E-2022","active_users":5,"requested_seats":3}` |
| "Prorated seat charge failed—3DS authentication required." | `402 Payment Required` | `E-2023` | EU PSD2 / 3DS or card decline blocked instant proration invoice | `{"error":"E-2023","requires_3ds":true}` |
| "Downgrade scheduled—excess resources exceed Free limits." | `422 Unprocessable Entity` | `E-2024` | Org exceeds Free seat/gateway cap or has custom Enterprise MSA lock | `{"error":"E-2024","excess_seats":3,"effective_at":"period_end"}` |
| "Pro-to-Enterprise migration requires Billing Tier 2." | `403 Forbidden` | `E-2025` | Mid-term annual Pro credit cannot self-serve convert to MSA | `{"error":"E-2025","queue":"billing-tier2"}` |

### Sample API Error Response (`E-2022`)

```json
{
  "error": {
    "code": "E-2022",
    "message": "Cannot reduce seats below active user count (5 active users). Deactivate users first.",
    "active_users": 5,
    "requested_seats": 3,
    "request_id": "req_33d1f9b02a77",
    "timestamp": "2026-12-22T10:15:40Z"
  }
}
```

### Sample `np-billing-engine` and `np-entitlement-sync` Log Lines

```text
2026-12-22T10:12:08Z level=INFO service=np-billing-engine event=seat_proration_charged org_id=org_1112 delta=+2 days_remaining=15 amount_eur=25 invoice_id=inv_2026_12_5101
2026-12-22T10:15:40Z level=WARN service=np-billing-engine event=seat_update_rejected code=E-2022 org_id=org_1112 active_users=5 requested=3
2026-12-22T10:18:02Z level=INFO service=np-entitlement-sync event=quota_updated org_id=org_1112 plan=Pro api_limit_rpm=600 sync_ms=420
```

## Diagnostic Checklist (Before Making Changes)

Review each item with the customer before changing subscription plans or seat counts:

1. **Confirm Admin role and exact org ID**: Ensure the requester manages the right workspace in the top-left switcher.
2. **Compare active users vs. purchased seats**: Check `Settings > Organization > Users` (including `invited` seats) against `seat_count` in `Settings > Billing > Plan & Seats`.
3. **Check billing interval and renewal date**: Confirm whether the workspace is on **monthly** or **annual** billing and note exact days remaining in the period.
4. **Inspect prorated credit ledger balance**: Verify existing credits before diagnosing "unexpected" invoice totals or discounts.
5. **Confirm valid card / 3DS readiness**: Before adding seats mid-cycle, confirm the default payment method is not expired or past due.
6. **Review Free-tier impact before downgrading**: Warn Pro customers that on the downgrade effective date, API rate limits drop from **600 req/min to 60 req/min**, excess seats pause, and telemetry older than Free retention becomes read-only/archived.
7. **Screen for >€200 disputes**: If the customer disputes a proration charge or invoice discrepancy **over €200**, stop and escalate to `billing-tier2` (`kb-05`).

## Step-by-Step Resolution Procedures

### Procedure A (Standard Fix — Dashboard Upgrades, Seat Changes & Downgrades)

1. **Upgrade Free → Pro (€99/month or €990/year)**: Open `Settings > Billing > Plan & Seats`, click **Upgrade to Pro**, choose **Monthly (€99/mo)** or **Annual (€990/yr)**, enter payment details, and confirm. Quotas (600 req/min API, 24h business-hours SLA) activate within 30 seconds.
2. **Add seats**: Open `Settings > Billing > Plan & Seats > Manage Seats`, raise the seat count, review the on-screen prorated charge preview, and confirm. The prorated invoice bills immediately.
3. **Remove seats (two-step required)**:
   - First, open `Settings > Organization > Users` and **deactivate or remove** the departing user(s) (or cancel pending invites).
   - Second, open `Settings > Billing > Plan & Seats > Manage Seats`, decrease the seat count, and save. Unused **prorated credit** posts automatically to the next invoice.
4. **Downgrade Pro → Free**: Open `Settings > Billing > Plan & Seats`, click **Switch to Free**, acknowledge the end-of-period quota summary, and confirm. The transition executes automatically at the **end of the current billing period**.

### Procedure B (Advanced / CLI or API Fix — Inspect, Preview Proration & Update Seats)

An **Admin** using an Admin-scoped API key can preview exact proration before committing seat changes via `https://api.nordicpulse.cloud/v1`.

1. **Inspect current subscription, seat count, and credit ledger:**

```bash
curl -sS -X GET \
  "https://api.nordicpulse.cloud/v1/orgs/org_1112/billing/subscription" \
  -H "Authorization: Bearer $NP_ADMIN_API_KEY" \
  -H "Accept: application/json"
```

Expected response (`200 OK`):

```json
{
  "org_id": "org_1112",
  "plan_tier": "Pro",
  "billing_cycle": "monthly",
  "seat_count": 5,
  "active_users": 4,
  "credit_balance_eur": 0,
  "current_period_end": "2027-01-05T00:00:00Z",
  "scheduled_downgrade_to": null
}
```

2. **Preview exact daily proration before modifying seats:**

```bash
curl -sS -X POST \
  "https://api.nordicpulse.cloud/v1/orgs/org_1112/billing/seats/preview" \
  -H "Authorization: Bearer $NP_ADMIN_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{ "target_seat_count": 4 }'
```

Expected response (`200 OK`):

```json
{
  "current_seats": 5,
  "target_seats": 4,
  "days_remaining": 14,
  "prorated_charge_eur": 0,
  "prorated_credit_eur": 11,
  "effective_immediately": true
}
```

3. **Apply the seat reduction:**

```bash
curl -sS -X PATCH \
  "https://api.nordicpulse.cloud/v1/orgs/org_1112/billing/seats" \
  -H "Authorization: Bearer $NP_ADMIN_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{ "target_seat_count": 4 }'
```

### Procedure C (Alternative Workaround — Enterprise Migration & Downgrade Undo)

1. **Upgrade Pro → Enterprise (custom MSA, `E-2025`)**: Do not cancel Pro manually. Route the customer to Enterprise Sales and `billing-tier2` so remaining prepaid Pro Annual value is credited directly onto the custom annual contract invoice without dropping quotas or SSO onboarding.
2. **Cancel a scheduled Pro → Free downgrade**: As long as the current billing period has not yet ended, an Admin can open `Settings > Billing > Plan & Seats` and click **Keep Pro Plan** to clear `scheduled_downgrade_to` with zero data archival or quota disruption.

## Common Edge Cases & Pitfalls

1. **Deactivating a user does not automatically reduce billed seats**
   - *Root Cause*: `np-billing-engine` keeps purchased `seat_count` reserved so Admins can immediately invite a replacement without re-billing.
   - *Exact Fix*: After deactivating a user in `Settings > Organization > Users`, explicitly lower `seat_count` under `Settings > Billing > Plan & Seats > Manage Seats` (`E-2022` prevents lowering below active users).
2. **Same-day add-then-remove seat looks like a double charge**
   - *Root Cause*: Adding a seat issues an immediate prorated charge line item; removing it the same day creates a matching prorated credit line item on the next cycle/ledger rather than deleting the first invoice.
   - *Exact Fix*: Show the customer both line items and their `credit_balance_eur` under `Settings > Billing > Invoices`.
3. **Pro → Free downgrade drops API rate limit from 600 req/min to 60 req/min**
   - *Root Cause*: `np-entitlement-sync` lowers the organization's shared API quota at period end; high-volume IoT gateways immediately begin receiving HTTP `429`.
   - *Exact Fix*: Warn customers before downgrade to batch ingestion via `POST /v1/telemetry/batch` (`kb-08`) or stay on Pro if traffic exceeds 60 req/min.
4. **Historical telemetry archived after Pro → Free transition**
   - *Root Cause*: Free tier retains a shorter active telemetry window than Pro.
   - *Exact Fix*: Reassure customers that older data is not instantly deleted on downgrade day—it becomes read-only/archived and is restored if the workspace re-upgrades to Pro or Enterprise.
5. **EU PSD2 / 3DS blocks instant off-session seat addition (`E-2023`)**
   - *Root Cause*: Issuing bank requires interactive Strong Customer Authentication before settling the prorated seat charge.
   - *Exact Fix*: Direct the Admin to complete the interactive 3DS prompt in `Settings > Billing > Payment Methods` and retry seat addition.
6. **Prorated credit on annual plans does not convert to cash**
   - *Root Cause*: Removing seats mid-year generates ledger credit for future renewals/additions rather than a bank refund.
   - *Exact Fix*: Confirm ledger credit applies automatically on the next annual renewal; if the customer disputes a balance **over €200**, escalate to `billing-tier2`.

## Customer Communication Templates

### Template 1: Asking Clarifying Questions

> Hello,
>
> I'd be happy to help with your plan upgrade, seat adjustment, or downgrade. Could you confirm a few details?
> 1. Which plan tier and billing cycle are you moving from and to (Free, Pro Monthly €99, Pro Annual €990, or Enterprise)?
> 2. How many active users do you currently need vs. how many seats are shown under **Settings > Billing > Plan & Seats**?
> 3. If you are reviewing an invoice charge or credit, please share the **Invoice ID** (no card numbers needed).
>
> Best regards,  
> NordicPulse Cloud Support

### Template 2: Confirming Resolution

> Hello,
>
> All set! To summarize, your workspace subscription change has been completed: [upgraded to Pro / updated seat count from X to Y with prorated charge/credit applied / scheduled Pro-to-Free transition for the end of the current billing period].
>
> Updated PDF invoices and any prorated ledger credits are always visible under **Settings > Billing > Invoices**. Let us know if you need help adjusting roles or API quotas.
>
> Best regards,  
> NordicPulse Cloud Support

## Tier 2 Escalation Runbook

Stop self-serve troubleshooting and escalate immediately to **`billing-tier2`** if **any** of the following hard criteria apply:

- Any **proration discrepancy or billing dispute exceeding €200** (100% mandatory per `kb-05` and `kb-12`).
- Migrating an active **Pro Annual (€990/year)** organization mid-term onto a custom **Enterprise** MSA (`E-2025`).
- An **accidental downgrade** that already took effect and requires emergency restoration of Pro/Enterprise quotas, retention, or SAML SSO.
- Unexplained mismatch between `active_users` and `seat_count` preventing removal even after deactivating all excess users (`E-2022` backend sync bug).

### Mandatory Diagnostic Attachment Checklist

- [ ] Organization ID (`org_...`), Customer ID (`CUST-...`), and workspace slug
- [ ] Current plan tier, target plan tier, and billing cycle (`monthly` / `annual`)
- [ ] Purchased `seat_count`, `active_users` (including pending invites), and `credit_balance_eur`
- [ ] Invoice ID / proration preview ID and disputed EUR amount (if applicable)
- [ ] Internal error code (`E-2021`–`E-2025`), `request_id`, and UTC timestamp
- [ ] `current_period_end` date and whether `scheduled_downgrade_to` is set

## Related Internal Guides & Cross-References

- [04-role-permissions.md](./04-role-permissions.md) — Admin permissions for billing and deactivating users.
- [05-refund-policy.md](./05-refund-policy.md) — 14-day annual refund rule, monthly non-refundable rule, and >€200 Billing Tier 2 escalation.
- [07-failed-payments-vat.md](./07-failed-payments-vat.md) — Card retry schedule (3 retries over 7 days), 3DS, and EU VAT PDF invoices.
- [08-api-rate-limits.md](./08-api-rate-limits.md) — API quota impact (60 vs. 600 vs. 5000 req/min) when upgrading or downgrading.
- [11-sla-response-times.md](./11-sla-response-times.md) — Support SLA changes across Free, Pro, and Enterprise tiers.
- [12-escalation-gdpr-security.md](./12-escalation-gdpr-security.md) — Mandatory escalation rules for >€200 disputes, GDPR, security breaches, and legal threats.
