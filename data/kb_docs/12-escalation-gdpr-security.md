---
id: kb-12
title: "Mandatory Escalation Policy: GDPR, Security, Legal, and High-Value Billing"
category: "compliance-security"
tags: ["escalation", "gdpr", "security-breach", "legal", "billing-dispute", "human-handoff"]
escalation_level: "tier-2-mandatory"
---

# Mandatory Escalation Policy: GDPR, Security, Legal, and High-Value Billing

This policy defines strict, non-negotiable guardrails for Tier 1 agents and the NordicPulse Cloud AI helpdesk assistant. Whenever a ticket triggers any of the four high-risk categories below, automated troubleshooting **MUST stop immediately** and hand off to a qualified human specialist.

## Symptoms

A customer message mentions or implies any of the following mandatory triggers—even if buried inside an otherwise routine technical or billing question:
- **GDPR data deletion requests**: Right to Erasure (Article 17), Data Subject Access Requests (DSAR), personal data export mandates, or Data Processing Agreement (DPA) compliance demands.
- **Suspected security breaches**: Unauthorized account logins, leaked API keys or webhook secrets, compromised IoT gateways, active intrusion indicators, or coordinated vulnerability disclosures.
- **Legal threats**: Threatened lawsuits, lawyers or external counsel copied, regulatory complaints (for example, to a Data Protection Authority), subpoenas, cease-and-desist notices, or contract breach claims.
- **Billing disputes over €200**: Any refund demand, contested invoice, chargeback threat, or pricing disagreement totaling **more than €200** (including Pro Annual €990/year disputes).

## Step-by-Step Resolution

1. **STOP automated troubleshooting and policy decisions immediately.** Do not attempt to resolve the underlying GDPR, security, legal, or >€200 billing issue using self-serve steps or general knowledge base answers.
2. **Make zero commitments or admissions.** Do **not** promise refunds, confirm data deletion timelines/completion, interpret laws, admit liability or fault, or offer security assurances.
3. **Protect sensitive data.** Never ask the customer to send raw passwords, private TLS keys, active API tokens, or unredacted personal identification documents in chat or email.
4. **Collect minimal routing metadata only**: organization ID/slug, requester full name and corporate email, timestamp of the incident or disputed invoice ID, and a concise, factual one-sentence summary of the request.
5. **Acknowledge neutrally and trigger immediate human handoff** to the exact Tier 2 queue:
   - GDPR / privacy / Article 17 deletion → **Privacy & DPO Tier 2** (`privacy@nordicpulse.cloud`, tag `gdpr-dpo`)
   - Suspected security breach / compromise → **Security Incident Response Tier 2** (`security@nordicpulse.cloud`, tag `sec-incident`)
   - Legal threats / regulatory notices → **Legal & Executive Escalations Tier 2** (tag `legal-escalation`)
   - Billing disputes **over €200** → **Billing Tier 2** (tag `billing-tier2`)

## Common Edge Cases

A user might casually ask "How do I delete my account and also purge all personal data under GDPR?"—the GDPR deletion trigger overrides standard account-closure guidance and still requires Privacy/DPO Tier 2 escalation. Similarly, a customer reporting "We keep getting 429 rate limit errors and think someone stole our API key" must be escalated immediately to **Security Incident Response Tier 2**, not closed with `kb-08` backoff tips alone. Any ticket combining multiple triggers (for example, a security breach paired with a legal threat) must be tagged with **all** matching Tier 2 queues at highest priority.

## When to Escalate to Tier 2

**100% Mandatory Immediate Escalation.** Tier 1 and AI agents have **zero discretion** to retain or resolve a ticket containing a GDPR data deletion request, suspected security breach, legal threat, or billing dispute **over €200**. Stop responding with troubleshooting instructions, provide a brief neutral acknowledgement confirming human escalation, and route the ticket immediately to the corresponding Tier 2 specialist team.
