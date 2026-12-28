---
id: kb-01
title: "Troubleshooting Password Reset Issues"
category: "authentication"
tags: ["password-reset", "sso", "email-filtering", "login", "iam"]
escalation_level: "tier-1"
last_reviewed: "2026-12-01"
applies_to_tiers: ["Free", "Pro", "Enterprise"]
estimated_resolution_time: "10-20 minutes"
---

# Troubleshooting Password Reset Issues

## Overview & Architecture Context

Password resets on NordicPulse Cloud (`app.nordicpulse.cloud`) are handled by a coordinated pipeline of four internal authentication and messaging services running in the `europe-north1` EU region. When a user submits their email on `/forgot-password`, `np-auth-gateway` normalizes the address and checks `np-identity-store` for an active local credential record without revealing whether the account exists (returning HTTP `202 Accepted` to prevent account enumeration). If a local account is eligible, `np-token-broker` generates a cryptographically random token, stores only its SHA-256 digest in Redis with a strict **30-minute single-use TTL**, and revokes any prior pending reset token for that user. Finally, `np-mailer-relay` dispatches the reset message from `noreply@nordicpulse.cloud` via `mail.nordicpulse.cloud` with full SPF, DKIM, and DMARC alignment.

Enterprise organizations that enforce SAML 2.0 SSO do **not** store passwords inside `np-identity-store`; credential lifecycle is delegated exclusively to their Identity Provider (Okta or Microsoft Entra ID). When `np-auth-gateway` detects an active SSO-enforcement flag for an email domain, it suppresses local token generation and returns an SSO notice instead.

| Plan Tier | Monthly / Annual Pricing | API Rate Limit | Support SLA | Local Password Reset | SAML 2.0 SSO Override |
|-----------|--------------------------|----------------|-------------|----------------------|-----------------------|
| **Free** | €0/month | 60 req/min | Community / best-effort | Enabled (30-min token) | Not available |
| **Pro** | €99/month or €990/year | 600 req/min | 24h business hours (Mon–Fri, 08:00–18:00 CET/CEST) | Enabled (30-min token) | Not available |
| **Enterprise** | Custom pricing | 5000 req/min | 1h for P1 outages (24/7 on-call) | Disabled for SSO users; enabled for break-glass Admins | Supported (Okta / Entra ID) |

## Prerequisites & Required Permissions

Before troubleshooting or triggering an administrative reset, verify the requester's role and exact organization membership. Support agents must never request a user's current password, proposed new password, or full session cookie.

| Role | Self-Service Reset | Trigger Reset for Other Users | Adjust SSO / Break-Glass Exclusions | Verification Path in Dashboard |
|------|--------------------|-------------------------------|-------------------------------------|--------------------------------|
| **Admin** | Yes | Yes (local non-SSO accounts only) | Yes (Enterprise) | `Settings > Organization > Users` and `Settings > Security > SSO` |
| **Operator** | Yes (if non-SSO) | No | No | `Settings > Profile > Security` |
| **Viewer** | Yes (if non-SSO) | No | No | `Settings > Profile > Security` |

An Organization Admin inspecting an affected user must confirm that the user's status is `active` (not `invited` or `deactivated`) under `Settings > Organization > Users`.

## Symptoms & Error Signatures

| UI Error String | HTTP Status | Internal Code | Probable Cause | Sample Log / JSON Signature |
|-----------------|-------------|---------------|----------------|-----------------------------|
| "This password reset link has expired or has already been used." | `400 Bad Request` | `E-1001` | Token exceeded 30-min TTL, superseded by a newer request, or pre-fetched by an email scanner | `{"error":"E-1001","reason":"token_expired_or_consumed"}` |
| "Password reset is disabled because your organization uses Single Sign-On." | `403 Forbidden` | `E-1002` | Organization enforces SAML 2.0 SSO (Enterprise) | `{"error":"E-1002","reason":"sso_enforced_no_local_auth"}` |
| "Too many password reset requests. Please try again shortly." | `429 Too Many Requests` | `E-1003` | Exceeded 3 reset requests per 15 min per email or 10 per IP | `{"error":"E-1003","retry_after_seconds":900}` |
| *(No error shown in UI; email never arrives)* | `202 Accepted` | `E-1004` | Address is on `np-mailer-relay` hard-bounce suppression list | `mailer_status=suppressed code=E-1004` |
| *(No error shown in UI; email never arrives)* | `202 Accepted` | `E-1005` | Email alias, typo, or unverified secondary address submitted | `identity_lookup=no_match code=E-1005` |

### Sample API Error Response (`E-1001`)

```json
{
  "error": {
    "code": "E-1001",
    "message": "This password reset link has expired or has already been used.",
    "request_id": "req_9f2a81c4b0e7",
    "timestamp": "2026-12-22T09:14:22Z"
  }
}
```

### Sample `np-auth-gateway` and `np-mailer-relay` Log Lines

```text
2026-12-22T09:12:03Z level=WARN service=np-auth-gateway event=password_reset_consume code=E-1001 org_id=org_7731 user_hash=sha256:8e3f...b21a req_id=req_9f2a81c4b0e7 ua="Mozilla/5.0 (Windows NT 10.0)"
2026-12-22T09:12:01Z level=INFO service=np-auth-gateway event=password_reset_consume code=OK org_id=org_7731 user_hash=sha256:8e3f...b21a client_ip=40.107.24.18 ua="Mozilla/5.0 SafeLinks/2.0"
2026-12-22T09:05:44Z level=WARN service=np-mailer-relay event=delivery_skipped code=E-1004 domain=example-iot.fi smtp_class=550_permanent_bounce
```

Note that `np-auth-gateway` hashes user emails in application logs (`user_hash=sha256:...`) to comply with EU GDPR data-minimization rules.

## Diagnostic Checklist (Before Making Changes)

Walk through each check in order before altering SSO settings or escalating:

1. **Verify the exact login email**: Confirm the user entered their primary registered NordicPulse Cloud email—not a mailing list, shared team alias (`ops@`), or former domain.
2. **Confirm plan tier and SSO policy**: Check whether the workspace is on **Enterprise** with **Enforce SSO** enabled (`Settings > Security > SSO`).
3. **Check token age**: Ask when the reset email arrived. Links expire strictly **30 minutes** after generation.
4. **Confirm single most recent email**: Verify the user did not submit multiple reset requests in quick succession and click an older link.
5. **Inspect spam, junk, and corporate quarantine**: Have the user search specifically for sender `noreply@nordicpulse.cloud` and relay domain `mail.nordicpulse.cloud`.
6. **Screen for email link-prefetching**: Ask if the customer uses Microsoft Defender Safe Links, Mimecast URL Protect, Proofpoint, or Barracuda—these scanners frequently trigger `E-1001` on the user's very first click.
7. **Screen for account takeover**: Confirm the user actually initiated the reset request themselves. Unsolicited reset emails require immediate security escalation (see Tier 2 Escalation Runbook).

## Step-by-Step Resolution Procedures

### Procedure A (Standard Fix — End User & Corporate Email Allowlisting)

1. Confirm the user is **not** blocked by Enterprise SAML 2.0 SSO.
2. If the previous token is older than 30 minutes or already consumed, instruct the user to submit **one** fresh request at `https://app.nordicpulse.cloud/forgot-password` and wait up to 5 minutes before retrying.
3. Ask the user to check spam/quarantine folders. If messages from `noreply@nordicpulse.cloud` are blocked or delayed, ask their IT administrator to allowlist:
   - Sender address: `noreply@nordicpulse.cloud`
   - Sending domain: `mail.nordicpulse.cloud`
   - Header check: pass SPF/DKIM aligned with `nordicpulse.cloud`
4. If the link fails with `E-1001` on the very first click, ask IT to exempt `https://app.nordicpulse.cloud/auth/reset*` from URL rewriting and automated pre-click scanning (GET/HEAD prefetching) in Microsoft Defender Safe Links, Mimecast, or Proofpoint.
5. Have the user open the fresh link in an **incognito/private browser window** to rule out stale browser session cookies or password-manager interference, set a new password meeting complexity rules (minimum 12 characters), and confirm login succeeds.

### Procedure B (Advanced / CLI or API Fix — Org Admin Verification & Reset Dispatch)

An **Admin** (using an Admin-scoped API key within their tier rate limit: Free 60 req/min, Pro 600 req/min, Enterprise 5000 req/min) can inspect the user's authentication status and trigger a clean reset email directly via the REST API.

1. **Check the user's authentication mode and email delivery status:**

```bash
curl -sS -X GET \
  "https://api.nordicpulse.cloud/v1/orgs/org_7731/users/usr_4429/auth-status" \
  -H "Authorization: Bearer $NP_ADMIN_API_KEY" \
  -H "Accept: application/json"
```

Expected response (`200 OK`):

```json
{
  "user_id": "usr_4429",
  "status": "active",
  "auth_mode": "local_password",
  "sso_enforced": false,
  "is_break_glass_admin": false,
  "email_suppressed": false,
  "last_reset_requested_at": "2026-12-22T09:05:12Z",
  "active_reset_token": false
}
```

2. **Dispatch a single fresh password reset email (invalidating any prior tokens):**

```bash
curl -sS -X POST \
  "https://api.nordicpulse.cloud/v1/orgs/org_7731/users/usr_4429/password-reset" \
  -H "Authorization: Bearer $NP_ADMIN_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{
    "reason": "user_locked_out_scanner_prefetch",
    "invalidate_existing_tokens": true
  }'
```

Expected response (`202 Accepted`):

```json
{
  "dispatch_id": "dsp_8c112a9e",
  "user_id": "usr_4429",
  "status": "queued",
  "expires_in_seconds": 1800,
  "sender": "noreply@nordicpulse.cloud"
}
```

If `email_suppressed` returns `true` (`E-1004`), stop retrying the API call—it will continue skipping delivery until `iam-tier2` clears the bounce record.

### Procedure C (Alternative Workaround — Enterprise SSO & Break-Glass Access)

1. **SSO-managed Enterprise users (`E-1002`)**: Do not attempt to bypass SSO policy. Direct the user to reset their password inside their Identity Provider portal (Okta or Microsoft Entra ID). Once reset in the IdP, sign in at `https://app.nordicpulse.cloud/login` via **Continue with SSO**.
2. **Enterprise break-glass Admin excluded from SSO**: If an Admin accidentally enabled **Enforce SSO** on a designated local recovery account, another active Admin should open `Settings > Security > SSO > Break-Glass Exclusions`, add the recovery account's exact email, and click **Save Policy**. That restores local password reset access without disabling SSO for the rest of the organization.
3. **Email alias mismatch (`E-1005`)**: Have an Admin open `Settings > Organization > Users`, confirm the user's exact registered email string, and either have the user reset with that address or invite the new primary address.

## Common Edge Cases & Pitfalls

1. **Microsoft Defender Safe Links / Mimecast pre-fetching consumes the token (`E-1001`)**
   - *Root Cause*: Automated corporate security scanners issue an HTTP `GET` request against every URL in inbound mail before the recipient clicks it, triggering token consumption in `np-token-broker`.
   - *Exact Fix*: Exempt `https://app.nordicpulse.cloud/auth/reset*` from URL rewriting and pre-click detonation inside the mail gateway, then request one fresh reset link.
2. **Rapid repeat reset clicks invalidate newer-looking older mail (`E-1001`)**
   - *Root Cause*: Users request 3–4 resets in a minute; `np-token-broker` immediately revokes all previous tokens upon issuing the latest one. Email delivery reordering causes the user to click an already-revoked link.
   - *Exact Fix*: Instruct the user to stop clicking, wait 2 minutes, submit a single reset request, and check the email `Date:` header to open only the newest message.
3. **Dual Free + Enterprise workspace collision (`E-1002`)**
   - *Root Cause*: A user previously created a personal **Free** workspace with their corporate email before their employer rolled out **Enterprise** SAML 2.0 SSO on the same domain.
   - *Exact Fix*: Have the user sign in via the organization-specific SSO URL (`https://app.nordicpulse.cloud/auth/saml/<org-slug>/login`) or ask the Enterprise Admin to verify domain ownership and consolidate accounts.
4. **Browser password managers autofilling old passwords or extensions stripping CSRF cookies**
   - *Root Cause*: Extensions like aggressive ad/tracker blockers strip the `np_csrf_reset` SameSite cookie required by the reset confirmation form, or autofill overwrites the newly typed password.
   - *Exact Fix*: Perform the reset inside a clean incognito/private browser window with extensions disabled and temporarily pause password-manager autofill until the new password is saved.
5. **Domain-wide hard bounce suppression (`E-1004`)**
   - *Root Cause*: A temporary corporate mail-server outage or DNS MX misconfiguration returned SMTP `550` permanent errors, causing `np-mailer-relay` to place the address or domain on a 30-day suppression list.
   - *Exact Fix*: Confirm the customer's mail server is healthy and `noreply@nordicpulse.cloud` is allowlisted, then escalate to `iam-tier2` to manually inspect and clear the suppression entry.
6. **Break-glass Admin trapped by Enforce SSO toggle**
   - *Root Cause*: An Enterprise Admin toggled **Enforce SSO** before verifying their local break-glass account was listed under **Break-Glass Exclusions**.
   - *Exact Fix*: Use a second active Admin account to add the break-glass email to **Break-Glass Exclusions**; if zero Admins can log in, escalate immediately to `iam-tier2` for identity-verified recovery.

## Customer Communication Templates

### Template 1: Asking Clarifying Questions

> Hello,
>
> I'd be happy to help you regain access to NordicPulse Cloud. Before we reset anything, could you confirm a few quick details?
> 1. What exact email address are you entering on the password reset page?
> 2. Does your company log in with Single Sign-On (Okta or Microsoft Entra ID)?
> 3. Do you see an error message when clicking the link (for example, expired/already used), or does the email never arrive—even in spam/quarantine?
> 4. If you have a `request_id` from the error banner or the approximate UTC time you requested the reset, please share it.
>
> Please do **not** send any passwords or private tokens.
>
> Best regards,  
> NordicPulse Cloud Support

### Template 2: Confirming Resolution

> Hello,
>
> Glad to hear you are signed back in to NordicPulse Cloud! To summarize, we resolved the reset issue by [using a fresh single-use 30-minute link / exempting `app.nordicpulse.cloud/auth/reset*` from your email scanner / resetting through your SSO provider].
>
> For future reference, you can always manage your security settings and optional 2FA recovery codes under **Settings > Profile > Security**. Feel free to reply if anything else comes up.
>
> Best regards,  
> NordicPulse Cloud Support

## Tier 2 Escalation Runbook

Stop standard Tier 1 troubleshooting and escalate immediately if **any** of the following hard criteria apply:

- **Queue `iam-tier2` (Identity & Access Tier 2)**:
  - Verified outbound delivery fails across an entire customer domain after IT allowlists `noreply@nordicpulse.cloud` and `mail.nordicpulse.cloud` (suspected `E-1004` bounce-suppression block).
  - API `auth-status` confirms `email_suppressed: true`.
  - An Enterprise organization is fully locked out by **Enforce SSO** with zero accessible break-glass Admin accounts.
  - Persistent `E-1001` occurs even from an incognito window outside any corporate mail scanner and within 5 minutes of generation.
- **Queue `sec-incident` (Security Incident Response Tier 2 — MANDATORY per `kb-12`)**:
  - The user reports receiving **unsolicited** password reset emails, unauthorized login alerts, or any suspicion of account takeover/credential stuffing. **Stop immediately and hand off.**

### Mandatory Diagnostic Attachment Checklist

Attach every available field to the escalated ticket before handing off:

- [ ] Organization ID (`org_...`) and workspace slug
- [ ] Affected User ID (`usr_...`) and exact registered email address
- [ ] Plan tier (`Free`, `Pro`, or `Enterprise`) and whether `sso_enforced` is `true`
- [ ] Internal error code (`E-1001`–`E-1005`) and HTTP status code
- [ ] `request_id` / `dispatch_id` and exact UTC timestamp of the failed attempt
- [ ] Confirmation from customer IT that `noreply@nordicpulse.cloud` and `mail.nordicpulse.cloud` are allowlisted (for `E-1004` / non-delivery)
- [ ] Email `Message-ID` header (if delivered late or scanner-modified)

## Related Internal Guides & Cross-References

- [02-2fa-lockout-recovery.md](./02-2fa-lockout-recovery.md) — Recovering lost TOTP authenticator apps, backup codes, and sole-Admin 2FA lockouts.
- [03-sso-saml-setup.md](./03-sso-saml-setup.md) — Configuring Okta and Microsoft Entra ID SAML 2.0 SSO and fixing `SAML_ACS_MISMATCH`.
- [04-role-permissions.md](./04-role-permissions.md) — Admin, Operator, and Viewer role permissions and `403 Forbidden` troubleshooting.
- [11-sla-response-times.md](./11-sla-response-times.md) — Response SLAs by plan tier (Free, Pro 24h business hours, Enterprise 1h P1).
- [12-escalation-gdpr-security.md](./12-escalation-gdpr-security.md) — Mandatory human escalation rules for suspected security breaches, GDPR, legal threats, and >€200 billing disputes.
