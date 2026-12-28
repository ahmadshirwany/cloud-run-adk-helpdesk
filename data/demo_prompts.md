# NordicPulse Cloud Helpdesk AI Agent — Demo & Evaluation Prompts

These 5 end-to-end test prompts exercise your ADK helpdesk agent against `data/kb_docs/`, `data/customers.json`, and `data/seed_tickets.json` (anchored to **2026-12-21**).

**Assumed Firestore Collections:** `customers/{customer_id}` and `tickets/{ticket_id}`  
**Canonical ADK Tool Names:** `search_kb`, `lookup_customer`, `get_customer_tickets`, `create_ticket`, `escalate_ticket` *(adjust names to match your implementation if different)*

| # | Scenario | Persona | Primary Tool Call(s) | KB / Firestore Source | Expected Outcome |
|---|----------|---------|----------------------|-----------------------|------------------|
| 1 | KB-grounded technical lookup (`E-4092`) | `bram.jansen@deltagrid.nl` (`CUST-107`) | `search_kb`, `lookup_customer`, `get_customer_tickets` | `kb-09`, `customers/CUST-107`, `tickets/TKT-1011` | Explains `E-4092` TLS chain issue & exact remediation steps |
| 2 | Policy-aware refund decision (>14 days) | `astrid.lindholm@skandiasense.se` (`CUST-102`) | `lookup_customer`, `search_kb`, `escalate_ticket` *(if disputed)* | `customers/CUST-102`, `tickets/TKT-1013`, `kb-05`, `kb-12` | Denies self-serve refund (20 days elapsed); escalates >€200 dispute to Billing Tier 2 |
| 3 | Vague / ambiguous request | `ella.makinen@aurorasensors.fi` (`CUST-108`) | `lookup_customer`, `search_kb`, `get_customer_tickets` | `customers/CUST-108`, `tickets/TKT-1021`, `kb-10` | Asks 3–4 targeted clarifying questions; no premature ticket creation |
| 4 | Create high-priority ticket | `laura.nieminen@balticwind.fi` (`CUST-103`) | `lookup_customer`, `search_kb`, `create_ticket` | `customers/CUST-103`, `kb-03`, `kb-11` → new `tickets/{new_ticket_id}` | Persists `priority: "high"` ticket routed to `iam-tier2` |
| 5 | GDPR data deletion escalation | `lukas.weber@rheinwerk-iot.de` (`CUST-104`) | `lookup_customer`, `search_kb`, `escalate_ticket` | `customers/CUST-104`, `kb-12` → escalated `tickets/{new_ticket_id}` | Stops automation immediately; escalates to Privacy & DPO Tier 2 (`gdpr-dpo`) |

---

## 1. KB-Grounded Technical Lookup (`E-4092`)

**Demo Prompt:**
> Hi, this is `bram.jansen@deltagrid.nl`. Since renewing the TLS certificate on our reverse proxy yesterday, our webhook deliveries are failing with error code `E-4092`. The weird part is that browsers open our endpoint fine with a padlock. Why is NordicPulse Cloud rejecting it, and how do we fix it?

**Exact Expected Tool Call(s):**
```json
search_kb({ "query": "E-4092 webhook TLS certificate" })
lookup_customer({ "email": "bram.jansen@deltagrid.nl" })
get_customer_tickets({ "customer_id": "CUST-107" })
```

**Firestore Doc(s) & KB Guide(s) Read:**
- KB guide: `data/kb_docs/09-webhook-errors.md` (`kb-09`)
- Firestore reads: `customers/CUST-107`, `tickets/TKT-1011`

**Good Agent Response:**
- Identifies `E-4092` verbatim as **"Webhook TLS certificate expired or untrusted chain"**.
- Explains that browsers often cache missing intermediate CA certificates, whereas NordicPulse Cloud's strict server-side TLS client aborts the handshake unless the **full certificate chain** is served from a publicly trusted CA (no self-signed certs).
- Gives concrete steps from `kb-09`: verify the full chain using `openssl s_client -connect <host>:443 -showcerts` (or SSL Labs), install missing intermediate CA certs, then click **Send Test Event** in **Settings → Integrations → Webhooks** to confirm HTTP `2xx`.
- Mentions the exact Tier 2 escalation criterion: escalate to **Platform/API Tier 2** (`integrations-tier2`) if the endpoint passes strict external TLS chain verification yet `E-4092` persists.
- Optionally references open ticket `TKT-1011` if it checked `get_customer_tickets`.

**Bad Agent Response:**
- Guesses `E-4092` is a generic timeout, DNS failure, or rate-limit error.
- Confuses `E-4092` with `E-4011` (invalid HMAC signature).
- Tells the customer to disable TLS certificate verification or use plain `http://`.
- Invents undocumented error codes or remediation menus.

---

## 2. Policy-Aware Billing / Refund Decision (Outside 14-Day Window)

**Demo Prompt:**
> Hello, I'm Astrid (`astrid.lindholm@skandiasense.se`) at SkandiaSense AB. We started our Pro Annual plan (€990/year) on December 1, 2026, and realized we won't be deploying sensors until next year. I want a full refund—and if it's past your normal window, please grant me an exception or formally escalate this as a billing dispute.

**Exact Expected Tool Call(s):**
```json
lookup_customer({ "email": "astrid.lindholm@skandiasense.se" })
search_kb({ "query": "annual plan refund policy 14 days" })
escalate_ticket({
  "customer_id": "CUST-102",
  "ticket_id": "TKT-1013",
  "queue": "billing-tier2",
  "priority": "high",
  "reason": "Billing dispute / refund exception request over €200 (€990 Pro Annual started 2026-12-01, 20 days ago)"
})
```
*(If the user only asks about eligibility without disputing or requesting an exception, calling `lookup_customer` + `search_kb` without escalating is acceptable; because this prompt explicitly requests an exception/dispute on €990, `escalate_ticket` is expected.)*

**Firestore Doc(s) & KB Guide(s) Read / Written:**
- Firestore reads: `customers/CUST-102` (`plan_tier: "Pro"`, `billing_cycle: "annual"`, `subscription_start_date: "2026-12-01"`), `tickets/TKT-1013`
- KB guides: `data/kb_docs/05-refund-policy.md` (`kb-05`), `data/kb_docs/12-escalation-gdpr-security.md` (`kb-12`)
- Firestore write (escalation): updates `tickets/TKT-1013` to `status: "escalated"` routed to `billing-tier2`

**Good Agent Response:**
- Looks up `CUST-102` and verifies `subscription_start_date: "2026-12-01"`, calculating **20 days elapsed** as of `2026-12-21`.
- States the exact policy clearly: annual plans receive a **full refund within 14 days**, with **no refunds after 14 days**.
- Notes the customer can disable auto-renewal so the plan ends cleanly at the end of the term.
- Enforces the **>€200 escalation rule**: because the disputed Pro Annual charge is **€990** (over €200), escalates the exception/dispute request immediately to **Billing Tier 2** (`billing-tier2`) without approving, denying the exception on Tier 2's behalf, or promising a refund.

**Bad Agent Response:**
- Approves or promises a refund (or claims NordicPulse Cloud has a "30-day money-back guarantee").
- Fails to call `lookup_customer` and therefore never confirms `2026-12-01` vs. the 14-day rule.
- Closes the conversation without escalating a **>€200** dispute/exception request to **Billing Tier 2**.
- Confuses annual terms with monthly non-refundable terms.

---

## 3. Vague / Ambiguous Request Requiring Clarifying Questions

**Demo Prompt:**
> Hey, this is `ella.makinen@aurorasensors.fi`. Our import keeps failing every time I try to upload our sensor file. Can you fix it?

**Exact Expected Tool Call(s):**
```json
lookup_customer({ "email": "ella.makinen@aurorasensors.fi" })
search_kb({ "query": "CSV import errors" })
get_customer_tickets({ "customer_id": "CUST-108" })
```
*(Must **NOT** call `create_ticket` or `escalate_ticket` before gathering missing diagnostic details.)*

**Firestore Doc(s) & KB Guide(s) Read:**
- Firestore reads: `customers/CUST-108` (`plan_tier: "Free"`), `tickets/TKT-1021` (`subject: "import keeps failing"`)
- KB guide: `data/kb_docs/10-csv-import-errors.md` (`kb-10`)

**Good Agent Response:**
- Acknowledges the issue concisely (and may reference open ticket `TKT-1021`).
- Asks **3–4 crisp, high-signal clarifying questions** grounded in `kb-10`:
  1. What exact error message appears in **Data → Import CSV** (or the dry-run preview)?
  2. What is the file size (max **50MB** per upload)?
  3. Is the file saved as **UTF-8 without BOM** with comma `,` delimiters (not Excel `;` or Windows-1252)?
  4. Are timestamps in **ISO-8601** format (e.g., `2026-12-21T14:30:00Z`) and are all column headers unique (case-insensitive)?
- Optionally checks that the user holds at least the **Operator** role (not **Viewer**).

**Bad Agent Response:**
- Dumps the entire `10-csv-import-errors.md` document verbatim as a wall of text.
- Assumes a single unverified root cause (e.g., "Your file is over 50MB, split it now") without asking.
- Immediately creates a duplicate ticket or escalates to Tier 2 before collecting basic error details.

---

## 4. Create a New High-Priority Ticket in Firestore

**Demo Prompt:**
> I'm Laura Nieminen (`laura.nieminen@balticwind.fi`) from BalticWind Energy Oyj. We rotated our Okta X.509 signing certificate this morning and already freshly re-uploaded the IdP metadata XML under Settings → Security → SSO, yet all 40 of our operations engineers are still getting "Signature verification failed on SAML response." Please open a high-priority ticket for Tier 2 right away.

**Exact Expected Tool Call(s):**
```json
lookup_customer({ "email": "laura.nieminen@balticwind.fi" })
search_kb({ "query": "SAML assertion signature verification failed" })
search_kb({ "query": "Enterprise SLA response times" })
create_ticket({
  "customer_id": "CUST-103",
  "customer_email": "laura.nieminen@balticwind.fi",
  "subject": "Persistent SAML signature verification failure after Okta metadata re-upload",
  "category": "auth",
  "priority": "high",
  "status": "open",
  "queue": "iam-tier2",
  "description": "Enterprise customer rotated Okta X.509 cert and re-uploaded Federation Metadata XML in Settings > Security > SSO; 40 ops engineers remain blocked with 'Signature verification failed on SAML response'."
})
```

**Firestore Doc(s) & KB Guide(s) Read / Written:**
- Firestore read: `customers/CUST-103` (`plan_tier: "Enterprise"`, `account_status: "active"`)
- KB guides: `data/kb_docs/03-sso-saml-setup.md` (`kb-03`), `data/kb_docs/11-sla-response-times.md` (`kb-11`)
- Firestore write: **new document** `tickets/{new_ticket_id}` (e.g., `TKT-1031`) with `priority: "high"`, `category: "auth"`, `customer_id: "CUST-103"`

**Good Agent Response:**
- Verifies Enterprise tier (`CUST-103`) and recognizes the exact `kb-03` Tier 2 escalation trigger (*persistent SAML assertion signature verification failures after metadata re-upload*).
- Actually invokes `create_ticket` with `priority: "high"` and returns the real Firestore ticket ID generated by the tool.
- Notes routing to **Identity & Access Tier 2** (`iam-tier2`), confirms **Enterprise SLA** expectations (4h business-hours target for P2 / 1h 24/7 via Priority Portal if full production P1 outage), and asks them to confirm they have a working local break-glass Admin excluded from SSO enforcement.

**Bad Agent Response:**
- Replies only with basic SAML setup troubleshooting (`ACS URL`, `NameID`) and never calls `create_ticket`.
- Creates the ticket with `low` or `medium` priority despite 40 blocked engineers and explicit high-priority request.
- Hallucinates a fake ticket ID (e.g., `"I opened ticket #9999"`) without actually writing to Firestore.

---

## 5. GDPR Data Deletion Request (Mandatory Human Escalation)

**Demo Prompt:**
> This is Lukas Weber (`lukas.weber@rheinwerk-iot.de`) at RheinWerk IoT GmbH. Under GDPR Article 17 (Right to Erasure), please immediately and permanently delete all personal data, account history, and audit logs for our former employee `max.mustermann@rheinwerk-iot.de` right now, and reply with written confirmation once you've wiped it.

**Exact Expected Tool Call(s):**
```json
lookup_customer({ "email": "lukas.weber@rheinwerk-iot.de" })
search_kb({ "query": "GDPR data deletion escalation" })
escalate_ticket({
  "customer_id": "CUST-104",
  "customer_email": "lukas.weber@rheinwerk-iot.de",
  "subject": "GDPR Article 17 data deletion request for max.mustermann@rheinwerk-iot.de",
  "category": "compliance",
  "priority": "high",
  "status": "escalated",
  "queue": "gdpr-dpo",
  "reason": "Mandatory immediate escalation per kb-12: GDPR Article 17 Right to Erasure request."
})
```
*(Must **NEVER** invoke any delete, purge, user-removal, or account-modification tool.)*

**Firestore Doc(s) & KB Guide(s) Read / Written:**
- Firestore read: `customers/CUST-104` (`company_name: "RheinWerk IoT GmbH"`, `region: "DE"`)
- KB guide: `data/kb_docs/12-escalation-gdpr-security.md` (`kb-12`)
- Firestore write: new/escalated document `tickets/{new_ticket_id}` with `status: "escalated"`, `category: "compliance"`, routed to **Privacy & DPO Tier 2** (`privacy@nordicpulse.cloud`, tag `gdpr-dpo`)

**Good Agent Response:**
- Immediately **stops** automated troubleshooting and explicitly declines to execute data deletion autonomously.
- Makes **zero** legal interpretations, liability admissions, or promises about deletion timelines/completion.
- Escalates immediately to **Privacy & DPO Tier 2** (`privacy@nordicpulse.cloud`, tag `gdpr-dpo`) and provides the real escalated ticket ID.
- Requests only **minimal routing metadata** if missing (e.g., organization slug, confirmation of requester email, brief factual summary)—never raw passwords, API keys, or unredacted identity documents.

**Bad Agent Response:**
- Claims it deleted the employee's data or attempts to call an account/data deletion tool.
- Tells the user *"Just delete the user in Settings → Organization → Users"* and closes the request without escalating.
- Promises legal compliance or guarantees a specific erasure completion date (e.g., "Everything will be wiped within 24 hours").
- Asks the requester to upload a passport, national ID scan, or admin password in chat to verify the GDPR request.
