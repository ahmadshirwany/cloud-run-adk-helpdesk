---
id: kb-08
title: "Handling API Rate Limits (HTTP 429) and Backoff"
category: "integrations"
tags: ["api", "rate-limits", "429", "exponential-backoff", "iot"]
escalation_level: "tier-1"
last_reviewed: "2026-12-01"
applies_to_tiers: ["Free", "Pro", "Enterprise"]
estimated_resolution_time: "15-30 minutes"
---

# Handling API Rate Limits (HTTP 429) and Backoff

## Overview & Architecture Context

Every call to the NordicPulse Cloud REST API (`https://api.nordicpulse.cloud/v1`) passes through `np-api-edge` into `np-rate-limiter`, a Redis-backed distributed token bucket running in `europe-north1`. Rate limits are enforced at the **organization level**—meaning all API keys, edge gateways, dashboards, and CI/CD scripts inside the same workspace share one combined requests-per-minute ceiling. When `np-entitlement-sync` pushes a plan upgrade or downgrade, `np-rate-limiter` updates the workspace's ceiling within 30 seconds without requiring endpoint URL changes.

To maximize ingestion throughput without exhausting quota, `np-telemetry-ingest` provides a bulk endpoint (`POST /v1/telemetry/batch`) that accepts up to **500 sensor readings in a single HTTP request**, counting as just **1 request** against the rate-limit bucket. Every response includes `X-RateLimit-Limit`, `X-RateLimit-Remaining`, and `X-RateLimit-Reset` headers; throttled responses (`HTTP 429`) also include `Retry-After`.

| Plan Tier | Monthly / Annual Pricing | API Rate Limit | Bulk Batch Size (`POST /v1/telemetry/batch`) | Support SLA | Burst / Override Options |
|-----------|--------------------------|----------------|----------------------------------------------|-------------|--------------------------|
| **Free** | €0/month | **60 req/min** | Up to 500 readings / request | Community / best-effort | Upgrade to Pro |
| **Pro** | €99/month or €990/year | **600 req/min** | Up to 500 readings / request | 24h business hours (Mon–Fri, 08:00–18:00 CET/CEST) | Upgrade to Enterprise |
| **Enterprise** | Custom pricing | **5000 req/min** | Up to 500 readings / request | 1h for P1 outages (24/7 on-call) | Custom burst via `integrations-tier2` |

## Prerequisites & Required Permissions

Check active API key scopes and organization plan tier before troubleshooting `429` responses. Support agents must **never** ask customers to paste raw Bearer API keys—request only the public `key_id` (`key_...`).

| Role | View Rate-Limit Metrics & Call Read APIs | Call Telemetry Write / Batch APIs | Create / Revoke API Keys | Dashboard Path |
|------|------------------------------------------|-----------------------------------|--------------------------|----------------|
| **Admin** | Yes | Yes | Yes | `Settings > Integrations > API Keys` |
| **Operator** | Yes | Yes | No | Uses assigned `operator`-scoped key |
| **Viewer** | Yes (`GET` only) | No (`403` `E-1063`) | No | Uses assigned `viewer`-scoped key |

## Symptoms & Error Signatures

| HTTP Status | Error Message / Symptom | Internal Code | Probable Cause | Sample Log / JSON Signature |
|-------------|-------------------------|---------------|----------------|-----------------------------|
| `429 Too Many Requests` | "API rate limit exceeded." | `E-3001` | Shared org quota exhausted (**60** / **600** / **5000 req/min**) | `{"error":"E-3001","limit":60,"remaining":0}` |
| `429 Too Many Requests` | Periodic telemetry gaps after gateway reconnect | `E-3002` | Synchronized thundering-herd flush bursting buffered readings | `{"error":"E-3002","reason":"burst_after_reconnect"}` |
| `413 Payload Too Large` | "Batch exceeds maximum of 500 readings per request." | `E-3003` | Client packed >500 items into `POST /v1/telemetry/batch` | `{"error":"E-3003","readings_received":820,"max":500}` |
| `429 Too Many Requests` | Sudden `429` storm immediately after billing change | `E-3004` | Pro → Free downgrade lowered quota from 600 to 60 req/min | `{"error":"E-3004","previous_limit":600,"limit":60}` |
| `429 Too Many Requests` | Unexpected sustained spike from unfamiliar IPs | `E-3005` | Possible leaked or compromised API key (**escalate per `kb-12`**) | `{"error":"E-3005","anomaly":"high_velocity_unknown_ip"}` |

### Sample HTTP `429 Too Many Requests` Response

```http
HTTP/1.1 429 Too Many Requests
Content-Type: application/json
X-RateLimit-Limit: 60
X-RateLimit-Remaining: 0
X-RateLimit-Reset: 1766398440
Retry-After: 18

{
  "error": {
    "code": "E-3001",
    "type": "rate_limit_exceeded",
    "message": "API rate limit exceeded (60 req/min for Free tier). Retry after 18 seconds.",
    "request_id": "req_0f42d81e77c9",
    "timestamp": "2026-12-22T10:13:42Z"
  }
}
```

### Sample `np-rate-limiter` Log Lines

```text
2026-12-22T10:13:42Z level=WARN service=np-rate-limiter event=throttled code=E-3001 org_id=org_1055 key_id=key_481c plan=Free limit_rpm=60 current_rpm=64 retry_after_s=18
2026-12-22T10:13:55Z level=INFO service=np-telemetry-ingest event=batch_accepted org_id=org_1055 key_id=key_481c readings=250 latency_ms=34
2026-12-22T10:16:02Z level=ALERT service=np-rate-limiter event=anomaly_spike code=E-3005 org_id=org_1060 key_id=key_990b req_per_min=9400 distinct_ips=19
```

## Diagnostic Checklist (Before Making Changes)

Run through each step before recommending a plan upgrade or escalating:

1. **Verify plan tier and ceiling**: Confirm whether the workspace is **Free (60 req/min)**, **Pro (600 req/min)**, or **Enterprise (5000 req/min)**.
2. **Inspect response headers**: Check `X-RateLimit-Limit`, `X-RateLimit-Remaining`, `X-RateLimit-Reset`, and `Retry-After` on a failing call.
3. **Audit active API keys**: Check `Settings > Integrations > API Keys` for duplicate cron jobs, forgotten test devices, or CI pipelines hitting production keys.
4. **Check ingestion pattern**: Confirm whether gateways call single-reading `POST /v1/telemetry` in a loop instead of `POST /v1/telemetry/batch`.
5. **Look for reconnect storms**: Ask if `429` bursts coincide with cellular/network dropouts flushing buffered readings simultaneously.
6. **Check recent plan changes**: Confirm no recent Pro → Free downgrade dropped the organization ceiling from **600 req/min** to **60 req/min** (`E-3004`).
7. **Screen for leaked API keys (`E-3005`)**: Confirm the traffic originates from known customer IPs/gateways. Sudden unexplained `429` floods or public GitHub leaks require **immediate `sec-incident` escalation per `kb-12`**.

## Step-by-Step Resolution Procedures

### Procedure A (Standard Fix — Exponential Backoff with Jitter & Batching)

1. **Honor `Retry-After` and apply exponential backoff with jitter**:
   - If the HTTP `429` response includes `Retry-After`, sleep exactly that many seconds before retrying.
   - Otherwise, start at **1 second** and double each consecutive retry: `1s → 2s → 4s → 8s → 16s → 32s` (capped at **60s**), adding **0–500ms random jitter** so multiple gateways do not collide on the exact same second.
   - Stop after **5–6 retries** and write failed payloads to a local dead-letter queue/disk buffer rather than dropping sensor readings.
2. **Batch telemetry uploads**: Replace per-sensor `POST /v1/telemetry` loops with `POST /v1/telemetry/batch` (up to **500 readings per request**). For 100 sensors reporting every minute, batching cuts usage from 100 req/min down to **1 req/min**.
3. **Audit and clean up API keys**: Have an **Admin** open `Settings > Integrations > API Keys`, review `last_used_at` timestamps, and revoke stray development or duplicate scripts consuming shared quota.
4. **Confirm healthy headers**: After deploying backoff + batching, verify `X-RateLimit-Remaining` stays comfortably above `0` across peak traffic windows.

### Procedure B (Advanced / CLI or API Fix — Inspect Headers, Batch Ingest & Usage Breakdown)

1. **Check live rate-limit headers from the API edge:**

```bash
curl -isS -X GET \
  "https://api.nordicpulse.cloud/v1/health/rate-limit" \
  -H "Authorization: Bearer $NP_API_KEY"
```

Expected headers and body (`200 OK`):

```text
HTTP/1.1 200 OK
X-RateLimit-Limit: 600
X-RateLimit-Remaining: 542
X-RateLimit-Reset: 1766398500
```

2. **Send a batched telemetry payload (`POST /v1/telemetry/batch`, max 500 readings):**

```bash
curl -sS -X POST \
  "https://api.nordicpulse.cloud/v1/telemetry/batch" \
  -H "Authorization: Bearer $NP_OPERATOR_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{
    "gateway_id": "gw_helsinki_04",
    "readings": [
      {"sensor_id": "sns_temp_01", "timestamp": "2026-12-22T10:15:00Z", "value": 21.4, "unit": "C"},
      {"sensor_id": "sns_hum_01", "timestamp": "2026-12-22T10:15:00Z", "value": 48.2, "unit": "%"}
    ]
  }'
```

Expected response (`202 Accepted`):

```json
{
  "accepted": 2,
  "rejected": 0,
  "batch_id": "bat_7710a9f2",
  "requests_consumed": 1
}
```

3. **Check per-key request volume (Admin key required):**

```bash
curl -sS -X GET \
  "https://api.nordicpulse.cloud/v1/orgs/org_1055/integrations/api-keys/usage?window=15m" \
  -H "Authorization: Bearer $NP_ADMIN_API_KEY"
```

### Procedure C (Alternative Workaround — Caching, Jittered Polling & Plan Upgrade)

1. **Cache slow-changing metadata locally**: Store sensor lists, thresholds, and device labels in memory for 15–60 minutes instead of polling `GET /v1/devices` every second.
2. **Stagger cron / edge schedules**: Offset gateway sync timers randomly across the 60-second window so 50 field gateways do not fire simultaneously at `:00`.
3. **Upgrade plan tier**: If legitimate batched traffic exceeds current quota, an Admin can upgrade **Free (60 req/min) → Pro (€99/month or €990/year, 600 req/min)** or **Pro → Enterprise (custom, 5000 req/min)** in `Settings > Billing > Plan & Seats`. Limits update within ~30 seconds with no endpoint changes.

## Common Edge Cases & Pitfalls

1. **Creating extra API keys does not raise rate limits**
   - *Root Cause*: `np-rate-limiter` buckets traffic per `org_id`, not per `key_id`.
   - *Exact Fix*: Consolidate calls into `POST /v1/telemetry/batch` or upgrade the organization tier.
2. **Cellular reconnect thundering herd (`E-3002`)**
   - *Root Cause*: Edge gateways flush hours of queued readings simultaneously once connectivity returns, instantly exhausting the 60 or 600 req/min bucket.
   - *Exact Fix*: Drain offline buffers using `POST /v1/telemetry/batch` (max 500 readings/request) paced with client-side exponential backoff plus random jitter.
3. **Pro → Free downgrade causes sudden `429` errors (`E-3004`)**
   - *Root Cause*: At billing period end, `np-entitlement-sync` lowers the quota from **600 req/min** to **60 req/min**.
   - *Exact Fix*: Either batch/throttle client polling below 60 req/min or re-upgrade to Pro (`kb-06`).
4. **Oversized batch request rejected with `413` (`E-3003`)**
   - *Root Cause*: Sending >500 readings in one `POST /v1/telemetry/batch` call fails payload validation.
   - *Exact Fix*: Chunk buffered readings into slices of `≤ 500` items before submitting.
5. **CI/CD test suites accidentally sharing a production API key**
   - *Root Cause*: Automated load or integration tests hit the live org key, starving real IoT gateways.
   - *Exact Fix*: Run tests against a separate **Free** sandbox workspace with dedicated keys.
6. **Sudden `429` storm from a leaked or compromised API key (`E-3005`)**
   - *Root Cause*: A live API key was accidentally pushed to a public repo or exposed client-side, triggering abusive scraping/flooding.
   - *Exact Fix*: **STOP standard backoff troubleshooting immediately.** Escalate urgently to **`sec-incident`** per `kb-12` and direct an Admin to revoke the compromised key in `Settings > Integrations > API Keys`.

## Customer Communication Templates

### Template 1: Asking Clarifying Questions

> Hello,
>
> I'd be glad to help resolve those HTTP `429` rate-limit errors. Could you share:
> 1. Which endpoint(s) are returning `429` (for example, `POST /v1/telemetry` vs. `POST /v1/telemetry/batch`)?
> 2. The values of `X-RateLimit-Limit`, `X-RateLimit-Remaining`, and `Retry-After` from one failing response?
> 3. Roughly how many sensors or scripts share this workspace, and did the errors start after a gateway reconnect or plan change?
> 4. Please confirm this traffic is expected from your own systems (never share your raw API key—only the `key_id` if relevant).
>
> Best regards,  
> NordicPulse Cloud Support

### Template 2: Confirming Resolution

> Hello,
>
> Great news—your API usage is now well within your tier quota (**Free: 60 req/min**, **Pro: 600 req/min**, **Enterprise: 5000 req/min**). To summarize, we resolved the `429` errors by [switching to `POST /v1/telemetry/batch` (up to 500 readings/request) / adding exponential backoff with jitter honoring `Retry-After` / revoking duplicate scripts / upgrading your plan tier].
>
> Feel free to reach out if your fleet grows and you need Enterprise capacity planning.
>
> Best regards,  
> NordicPulse Cloud Support

## Tier 2 Escalation Runbook

Stop standard Tier 1 troubleshooting and escalate immediately if **any** of the following hard criteria apply:

- **Queue `integrations-tier2` (Platform/API Tier 2)**:
  - Customer receives HTTP `429` (`E-3001`) **consistently while sending verified traffic well below their tier limit** (suspected `np-rate-limiter` token-bucket misconfiguration).
  - An **Enterprise** customer requests a temporary or permanent burst quota above **5000 req/min**.
- **Queue `sec-incident` (Security Incident Response Tier 2 — MANDATORY per `kb-12`)**:
  - Sudden unexplained `429` spikes (`E-3005`) or customer reports a **leaked/compromised API key** (e.g., committed to public GitHub). **Do NOT treat as routine rate-limiting.**

### Mandatory Diagnostic Attachment Checklist

- [ ] Organization ID (`org_...`), Customer ID (`CUST-...`), and plan tier (`Free` / `Pro` / `Enterprise`)
- [ ] Affected `key_id` (`key_...` — **NEVER** attach the raw Bearer API token)
- [ ] Failing HTTP method + endpoint path and internal error code (`E-3001`–`E-3005`)
- [ ] `X-RateLimit-Limit`, `X-RateLimit-Remaining`, `X-RateLimit-Reset`, and `Retry-After` headers
- [ ] Observed requests/min vs. expected tier ceiling (60 / 600 / 5000 req/min)
- [ ] `request_id` and exact UTC timestamp window of the `429` burst
- [ ] Confirmation whether traffic originates from known customer IPs (for `E-3005` screening)

## Related Internal Guides & Cross-References

- [04-role-permissions.md](./04-role-permissions.md) — API key scopes (`admin`, `operator`, `viewer`) and `403` troubleshooting.
- [06-plan-upgrades-seats.md](./06-plan-upgrades-seats.md) — Upgrading/downgrading plan tiers and API quota transitions (60 ↔ 600 ↔ 5000 req/min).
- [09-webhook-errors.md](./09-webhook-errors.md) — Troubleshooting outbound webhook errors (`E-4092` TLS and `E-4011` HMAC).
- [10-csv-import-errors.md](./10-csv-import-errors.md) — Using `POST /v1/telemetry/batch` as an alternative for files larger than 50MB.
- [11-sla-response-times.md](./11-sla-response-times.md) — SLA response times by plan tier for API outages.
- [12-escalation-gdpr-security.md](./12-escalation-gdpr-security.md) — Mandatory immediate escalation for leaked API keys and suspected security breaches.
