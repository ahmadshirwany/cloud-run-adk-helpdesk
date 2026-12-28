---
id: kb-02
title: "Two-Factor Authentication (2FA) Lockout Recovery"
category: "authentication"
tags: ["2fa", "mfa", "totp", "recovery-codes", "lockout", "iam"]
escalation_level: "tier-2-conditional"
last_reviewed: "2026-12-01"
applies_to_tiers: ["Free", "Pro", "Enterprise"]
estimated_resolution_time: "15-30 minutes (or 4-24h for Tier 2 sole-Admin verification)"
---

# Two-Factor Authentication (2FA) Lockout Recovery

## Overview & Architecture Context

NordicPulse Cloud protects workspace access with RFC 6238 time-based one-time password (TOTP) two-factor authentication (6-digit codes, SHA-1, 30-second time step, accepting a ±1 step tolerance window). During enrollment, `np-identity-store` encrypts the shared TOTP secret seed using a regional Cloud KMS key in `europe-north1` and generates **10 single-use, 10-character backup recovery codes** stored solely as Argon2id hashes—meaning neither support staff nor database administrators can ever read a user's recovery codes or TOTP seed in plaintext.

During sign-in, `np-auth-gateway` issues a short-lived `np_mfa_challenge` cookie (SameSite=Lax, Secure, HTTP-only, 10-minute TTL) after verifying the primary password. `np-token-broker` tracks consecutive failed 2FA submissions in Redis and enforces a **15-minute throttle after 5 consecutive failed attempts** to block brute-force guessing, alongside a 30-second replay guard preventing reuse of the same 6-digit code. Tier 1 agents and AI assistants are **strictly prohibited** from disabling, bypassing, or modifying 2FA directly on any account.

| Plan Tier | Monthly / Annual Pricing | API Rate Limit | Support SLA | Local TOTP 2FA | Recovery Authority |
|-----------|--------------------------|----------------|-------------|----------------|--------------------|
| **Free** | €0/month | 60 req/min | Community / best-effort | Optional (recommended) | Recovery code, or Tier 2 sole-owner verification |
| **Pro** | €99/month or €990/year | 600 req/min | 24h business hours (Mon–Fri, 08:00–18:00 CET/CEST) | Optional or Admin-enforced | Recovery code, peer Org Admin reset, or Tier 2 sole-Admin verification |
| **Enterprise** | Custom pricing | 5000 req/min | 1h for P1 outages (24/7 on-call) | Local TOTP (break-glass) + IdP MFA (SSO) | IdP IT Admin (for SSO), peer Org Admin, or Tier 2 sole-Admin verification |

## Prerequisites & Required Permissions

Before attempting recovery, verify whether the locked-out user belongs to a multi-Admin organization or is the sole Organization Admin, and confirm whether MFA is handled locally by NordicPulse Cloud or externally by an Enterprise Identity Provider.

| Role | Reset Own 2FA (While Logged In) | Reset Another User's 2FA | Required Verification / Path |
|------|---------------------------------|--------------------------|------------------------------|
| **Admin** | Yes | Yes (non-Admin or peer Admin with policy confirmation) | `Settings > Organization > Users > [User] > Reset 2FA` |
| **Operator** | Yes | No | `Settings > Profile > Security` (requires current TOTP or recovery code) |
| **Viewer** | Yes | No | `Settings > Profile > Security` (requires current TOTP or recovery code) |
| **Tier 1 / AI Agent** | Never | **Strictly Forbidden** | Must route sole-Admin lockouts to `iam-tier2` |

## Symptoms & Error Signatures

| UI Error String | HTTP Status | Internal Code | Probable Cause | Sample Log / JSON Signature |
|-----------------|-------------|---------------|----------------|-----------------------------|
| "Invalid verification code. Please check your authenticator app and try again." | `401 Unauthorized` | `E-1021` | Device clock drift >30s, wrong workspace entry in app, or wiped/mismatched seed | `{"error":"E-1021","attempts_remaining":3}` |
| "This verification code was already used. Wait for the next code." | `409 Conflict` | `E-1022` | Same 6-digit TOTP code submitted twice inside the same 30s window | `{"error":"E-1022","reason":"totp_replay_detected"}` |
| "Too many failed 2FA attempts. Account sign-in is paused for 15 minutes." | `429 Too Many Requests` | `E-1023` | 5 consecutive failed TOTP/recovery attempts triggered Redis lockout | `{"error":"E-1023","retry_after_seconds":900}` |
| "Invalid or already used recovery code." | `400 Bad Request` | `E-1024` | Typo in 10-character code or code was previously consumed | `{"error":"E-1024","reason":"recovery_code_invalid"}` |
| "Your verification session expired. Please sign in again." | `400 Bad Request` | `E-1025` | `np_mfa_challenge` cookie exceeded 10-min TTL or was stripped by browser extension/proxy | `{"error":"E-1025","reason":"mfa_challenge_missing"}` |

### Sample API Error Response (`E-1023`)

```json
{
  "error": {
    "code": "E-1023",
    "message": "Too many failed 2FA attempts. Account sign-in is paused for 15 minutes.",
    "retry_after_seconds": 900,
    "request_id": "req_4b90e21f7c33",
    "timestamp": "2026-12-22T10:21:08Z"
  }
}
```

### Sample `np-auth-gateway` Audit Log Lines

```text
2026-12-22T10:20:55Z level=WARN service=np-auth-gateway event=mfa_verify_failed code=E-1021 org_id=org_3084 user_hash=sha256:1c4a...99d2 attempt=4 method=totp req_id=req_4b90e21f7c11
2026-12-22T10:21:08Z level=WARN service=np-auth-gateway event=mfa_lockout_applied code=E-1023 org_id=org_3084 user_hash=sha256:1c4a...99d2 attempt=5 ttl_s=900 req_id=req_4b90e21f7c33
2026-12-22T10:28:14Z level=INFO service=np-auth-gateway event=mfa_reset_by_admin actor_role=Admin org_id=org_3084 target_user_hash=sha256:1c4a...99d2 method=forced_reenroll
```

## Diagnostic Checklist (Before Making Changes)

Complete these checks before requesting a peer Admin reset or opening a Tier 2 verification ticket:

1. **Confirm local 2FA vs. Enterprise IdP MFA**: Ask whether the user signs in with email/password or via Okta/Microsoft Entra ID SSO. NordicPulse Cloud cannot reset MFA factors owned by a customer's IdP.
2. **Verify device clock synchronization**: If the user still has their authenticator app and gets `E-1021`, check whether mobile or laptop system time differs from UTC by more than 30 seconds.
3. **Check for active 15-minute throttle (`E-1023`)**: Confirm whether five failed attempts occurred recently; wait the full 15 minutes before retrying valid codes.
4. **Search for 10-character backup recovery codes**: Ask the user to check password managers (1Password, Bitwarden, KeePass), printed IT onboarding sheets, or encrypted notes for the `nordicpulse-recovery-codes.txt` download.
5. **Confirm Org Admin availability**: Determine whether **another active Org Admin** exists in the workspace who can reset 2FA immediately.
6. **Screen for compromise indicators**: Ask if the device was stolen or if the user received unexpected login alerts (stolen unlocked device + possible session hijack requires immediate `sec-incident` escalation per `kb-12`).
7. **Assess proof-of-ownership readiness**: If sole-Admin escalation is unavoidable, confirm whether the user can email from the verified corporate domain and reference invoice/workspace metadata (without sending raw card numbers or ID scans).

## Step-by-Step Resolution Procedures

### Procedure A (Standard Fix — Clock Sync, Recovery Code, or Org Admin Reset)

1. **If the authenticator app is still present (`E-1021`)**: Instruct the user to enable automatic network time synchronization (Android/iOS/Windows/macOS), wait for a fresh 6-digit code cycle (avoiding `E-1022` replay), and retry sign-in at `https://app.nordicpulse.cloud/login`.
2. **If the authenticator app is lost but recovery codes exist**: Have the user enter their password, click **Use a recovery code** beneath the 6-digit TOTP prompt, enter one unused **10-character** backup code, and immediately navigate to `Settings > Profile > Security > Regenerate Authenticator` to enroll a new device and save a fresh set of 10 recovery codes.
3. **If no recovery codes exist and a peer Org Admin is reachable**: Instruct the user to contact their Org Admin directly. The Org Admin signs in, navigates to `Settings > Organization > Users`, selects the locked-out user, and clicks **Reset 2FA**.
4. Confirm the system sends a notification email to the user and flags their account for mandatory TOTP re-enrollment on the next login.
5. Verify the user signs in, scans the new QR code, tests one valid 6-digit code, and stores the newly generated 10-character recovery codes securely.

### Procedure B (Advanced / CLI or API Fix — Org Admin MFA Inspection & Reset)

An **Org Admin** (never Tier 1 support) can inspect MFA enrollment status and force a 2FA reset via the REST API using an Admin-scoped API key.

1. **Inspect the user's current MFA enrollment and throttle state:**

```bash
curl -sS -X GET \
  "https://api.nordicpulse.cloud/v1/orgs/org_3084/users/usr_9102/mfa" \
  -H "Authorization: Bearer $NP_ADMIN_API_KEY" \
  -H "Accept: application/json"
```

Expected response (`200 OK`):

```json
{
  "user_id": "usr_9102",
  "mfa_enabled": true,
  "mfa_provider": "totp_local",
  "recovery_codes_remaining": 0,
  "lockout_active": true,
  "lockout_expires_at": "2026-12-22T10:36:08Z"
}
```

2. **Force a 2FA reset requiring re-enrollment on next login (invalidates old TOTP seed and remaining recovery codes):**

```bash
curl -sS -X POST \
  "https://api.nordicpulse.cloud/v1/orgs/org_3084/users/usr_9102/mfa/reset" \
  -H "Authorization: Bearer $NP_ADMIN_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{
    "reason": "lost_mobile_device_verified_internally",
    "require_reenrollment": true,
    "revoke_active_sessions": true
  }'
```

Expected response (`200 OK`):

```json
{
  "user_id": "usr_9102",
  "mfa_reset": true,
  "require_reenrollment": true,
  "active_sessions_revoked": true,
  "reset_at": "2026-12-22T10:28:14Z"
}
```

### Procedure C (Alternative Workaround — IdP MFA & Sole-Admin Verification Prep)

1. **Enterprise SAML SSO users**: Direct the user to their corporate IT Helpdesk to reset their MFA factor inside Okta Verify or Microsoft Authenticator (Entra ID). NordicPulse Cloud does not need any change once the IdP issues a valid SAML assertion.
2. **Sole Org Admin lockout — Pro or Enterprise plans**: Tier 1 **must not** promise immediate unlock. Instruct the user to prepare for **Security/Identity Tier 2** (`iam-tier2`) manual verification by replying from their **verified corporate domain email** with:
   - Organization slug and registered email
   - Most recent NordicPulse Cloud **invoice ID** plus **last 4 digits only** of the billing card on file, **OR** a signed authorization letter on company letterhead from an authorized company officer (Director, CTO, or CISO).
3. **Sole Org Admin lockout — Free plan (no billing history)**: Instruct the user to reply from the verified sign-up email and supply at least two workspace identifiers created more than **7 days prior** (such as exact IoT gateway IDs, sensor names, or webhook endpoint hostnames) for Tier 2 manual review.

## Common Edge Cases & Pitfalls

1. **Mobile device UTC clock drift greater than 30 seconds (`E-1021`)**
   - *Root Cause*: Manual timezone adjustments or disabled NTP sync cause the authenticator app to generate codes for the wrong 30-second window.
   - *Exact Fix*: Toggle **Set time automatically** on the mobile device, restart the authenticator app, and submit a freshly generated code.
2. **TOTP code replay inside the same 30-second window (`E-1022`)**
   - *Root Cause*: A user submits a valid code right after a page refresh or right after testing it during enrollment; `np-token-broker` rejects reused codes for replay protection.
   - *Exact Fix*: Wait up to 30 seconds until the next 6-digit code rotates before clicking Verify.
3. **Enterprise SAML IdP MFA vs. NordicPulse Cloud local TOTP**
   - *Root Cause*: Users assume NordicPulse Cloud controls the push prompt from Okta Verify or Microsoft Authenticator during SSO login.
   - *Exact Fix*: Confirm `mfa_provider` is external IdP; direct the customer's IT administrator to reset the MFA factor in Okta or Entra ID.
4. **Free-tier single-user lockout with zero invoice history**
   - *Root Cause*: Free plans (€0/month) have no card on file or PDF invoices, so standard billing proof-of-ownership checks cannot be used.
   - *Exact Fix*: Escalate to `iam-tier2` with verified sign-up email ownership and historical workspace metadata created >7 days prior (gateway IDs/sensor names).
5. **Browser privacy extensions or corporate proxies stripping `np_mfa_challenge` (`E-1025`)**
   - *Root Cause*: Strict cookie blockers or MITM TLS proxies drop the HTTP-only `np_mfa_challenge` cookie between password verification and the 2FA screen, or the user leaves the tab idle for more than 10 minutes.
   - *Exact Fix*: Retry sign-in from an incognito/private browser window with tracker blockers paused and allowlist `app.nordicpulse.cloud` cookies.
6. **EU GDPR data-minimization constraint on identity verification**
   - *Root Cause*: Well-meaning locked-out users offer to upload passport photos, national ID scans, or full credit card numbers in support chat.
   - *Exact Fix*: Refuse raw ID scans and full card numbers immediately; accept only the sanctioned Tier 2 verification artifacts (invoice ID + last 4 digits, officer letter on letterhead, or >7-day Free workspace metadata).

## Customer Communication Templates

### Template 1: Asking Clarifying Questions

> Hello,
>
> I can help get your 2FA lockout resolved safely. Because NordicPulse Cloud enforces strict security rules on two-factor authentication, could you confirm:
> 1. Do you still have access to any of your **10-character backup recovery codes**?
> 2. Is there another **Organization Admin** in your workspace who can reset your 2FA under **Settings > Organization > Users**?
> 3. Do you sign in using an email/password, or via Enterprise SSO (Okta / Microsoft Entra ID)?
> 4. If your authenticator app is still installed, have you confirmed your device clock is set to automatic network time?
>
> Please do **not** send passwords, full card numbers, or photos of personal ID documents.
>
> Best regards,  
> NordicPulse Cloud Support

### Template 2: Confirming Resolution

> Hello,
>
> Your two-factor authentication access issue is now resolved [via recovery code sign-in / via your Organization Admin's 2FA reset / after Tier 2 identity verification]. Please confirm you have re-enrolled a new authenticator app under **Settings > Profile > Security** and saved your **10 new single-use backup recovery codes** in a secure password manager.
>
> Remember that you can also keep an updated secondary Admin on Pro and Enterprise workspaces to avoid future sole-Admin lockouts.
>
> Best regards,  
> NordicPulse Cloud Support

## Tier 2 Escalation Runbook

Stop standard Tier 1 troubleshooting and escalate immediately if **any** of the following hard criteria apply:

- **Queue `iam-tier2` (Security/Identity Tier 2 — MANDATORY)**:
  - The user lost **both** their TOTP authenticator app **and** all 10-character recovery codes **AND** is either the **sole Org Admin** or has no reachable Org Admin to reset them.
  - A Free-tier single-user owner requires manual ownership verification using >7-day workspace metadata.
  - **Hard Rule**: Tier 1 and AI agents may **never** disable, waive, or reset 2FA directly.
- **Queue `sec-incident` (Security Incident Response Tier 2 — MANDATORY per `kb-12`)**:
  - The device containing the authenticator app was **stolen while unlocked** and active session compromise is suspected.
  - The customer reports unexpected `E-1023` lockout alerts they did not trigger (possible credential stuffing / password compromise).

### Mandatory Diagnostic Attachment Checklist

Include every applicable field on the escalated ticket:

- [ ] Organization ID (`org_...`), workspace slug, and plan tier (`Free`, `Pro`, `Enterprise`)
- [ ] Locked-out User ID (`usr_...`) and registered email address
- [ ] Confirmation of whether other active Org Admins exist (admin count)
- [ ] Confirmation that the user has zero unused 10-character recovery codes
- [ ] Proof-of-ownership option ready (corporate email + invoice ID + last 4 digits **OR** officer letterhead **OR** >7-day Free workspace metadata — **never** full card numbers or ID scans)
- [ ] Error code (`E-1021`–`E-1025`), `request_id`, and UTC timestamp
- [ ] Note confirming whether SSO/IdP MFA is enabled

## Related Internal Guides & Cross-References

- [01-password-reset-issues.md](./01-password-reset-issues.md) — Resolving expired reset links, email filtering, and SSO password rules.
- [03-sso-saml-setup.md](./03-sso-saml-setup.md) — Configuring Okta/Entra ID SAML 2.0 SSO and break-glass Admin exclusions.
- [04-role-permissions.md](./04-role-permissions.md) — Admin vs. Operator vs. Viewer permissions and verifying Org Admin rosters.
- [11-sla-response-times.md](./11-sla-response-times.md) — First-response SLAs across Free, Pro (24h business hours), and Enterprise (1h P1).
- [12-escalation-gdpr-security.md](./12-escalation-gdpr-security.md) — Mandatory escalation rules for suspected breaches, GDPR requests, legal threats, and >€200 billing disputes.
