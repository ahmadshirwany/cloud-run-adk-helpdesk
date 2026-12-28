---
id: kb-11
title: "Support SLA Response Times and Severity Levels"
category: "support-policy"
tags: ["sla", "response-time", "p1", "support-tiers", "business-hours"]
escalation_level: "tier-1"
---

# Support SLA Response Times and Severity Levels

NordicPulse Cloud assigns first-response Service Level Agreement (SLA) targets based on each organization's subscription tier and ticket severity. Accurate classification ensures critical IoT production outages reach on-call engineers immediately.

## Symptoms

Customers inquire how quickly they can expect an initial reply after opening a ticket, wonder why a Friday evening submission was answered on Monday morning, or need clarification on how to trigger emergency outage escalation for production environments.

## Step-by-Step Resolution

1. Confirm the organization's plan tier and apply the exact first-response SLA:
   - **Free** (€0/month): **Community forum & best-effort** email support only—no guaranteed response SLA.
   - **Pro** (€99/month or €990/year): **24h business hours** first response (business hours are Mon–Fri, 08:00–18:00 CET/CEST, excluding Nordic and EU public holidays).
   - **Enterprise** (custom): **1h for P1 outages** with 24/7 on-call pager coverage, plus expedited business-hour targets for P2 (4h) and P3 (8h) requests.
2. Classify issue severity accurately before assigning the SLA clock:
   - **P1 (Critical Outage)**: Complete production outage, total telemetry ingestion stop across active gateways, or platform-wide login failure with no workaround.
   - **P2 (High / Degraded)**: Core feature impaired (for example, webhook delivery stalled or dashboard latency severe) while data ingestion remains operational.
   - **P3 (Normal / Question)**: Configuration questions, billing/VAT requests, CSV formatting help, or minor UI bugs.
3. Remind **Pro** customers that the **24h business hours** clock pauses outside Mon–Fri 08:00–18:00 CET/CEST (for example, a ticket submitted Friday at 17:00 CET has 1 hour elapsed before Monday 08:00 CET resumes the clock).
4. Instruct **Enterprise** customers facing a **P1 outage** to submit via the **Priority Portal** (marking severity `P1 - Critical`) or call their dedicated P1 hotline listed in their onboarding packet so the 24/7 on-call pager triggers within seconds.
5. Check `status.nordicpulse.cloud` first to verify whether the issue matches an active regional or platform-wide incident already under investigation.

## Common Edge Cases

Submitting an Enterprise P1 outage via a general sales email or community thread bypasses the 24/7 pager queue—always re-file or immediately re-tag the ticket as `enterprise-p1` so the **1h** clock is actively monitored. First-response SLAs measure time until a substantive human engineering/support response (not the automated ticket-creation acknowledgement). Note that Free workspaces do not become eligible for Pro/Enterprise SLAs until a paid plan is active.

## When to Escalate to Tier 2

Escalate immediately to **On-Call Engineering Tier 2** (`oncall-p1`) for any active **Enterprise P1 outage**, any suspected multi-tenant ingestion degradation affecting multiple customers on `status.nordicpulse.cloud`, or to **Support Management / Billing Tier 2** when a customer reports a confirmed SLA breach on a Pro or Enterprise plan requesting an SLA credit review.
