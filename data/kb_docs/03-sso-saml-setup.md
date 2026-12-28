---
id: kb-03
title: "Configuring SAML 2.0 SSO with Okta and Entra ID"
category: "authentication"
tags: ["sso", "saml", "okta", "entra-id", "acs-url", "iam"]
escalation_level: "tier-2-conditional"
last_reviewed: "2026-12-01"
applies_to_tiers: ["Enterprise"]
estimated_resolution_time: "20-45 minutes"
---

# Configuring SAML 2.0 SSO with Okta and Entra ID

## Overview & Architecture Context

Enterprise organizations on NordicPulse Cloud (`app.nordicpulse.cloud`) can delegate authentication to a corporate Identity Provider (IdP) such as Okta or Microsoft Entra ID using SAML 2.0. When a user initiates sign-in (SP-initiated) or clicks the NordicPulse tile in their IdP portal (IdP-initiated), `np-auth-gateway` routes the SAML request and response through `np-saml-broker`, which validates the XML digital signature, checks the `Destination` and Assertion Consumer Service (ACS) URL, enforces the Audience Restriction (`urn:nordicpulse:cloud:sp`), verifies `NotBefore` / `NotOnOrAfter` timestamps within a ±5-minute clock-skew window, and maps `NameID` plus optional `groups` claims against `np-identity-store` in `europe-north1`.

Once validated, `np-auth-gateway` mints a signed RS256 session JWT containing the user's `org_id` and assigned RBAC role. Local passwords are never stored for SSO-managed accounts; however, NordicPulse Cloud recommends keeping at least one designated **break-glass Admin** excluded from SSO enforcement so IT retains emergency access if the IdP experiences an outage or failed certificate rotation.

| Plan Tier | Monthly / Annual Pricing | API Rate Limit | Support SLA | SAML 2.0 SSO | Group-to-Role Mapping |
|-----------|--------------------------|----------------|-------------|--------------|-----------------------|
| **Free** | €0/month | 60 req/min | Community / best-effort | Not available | Not available |
| **Pro** | €99/month or €990/year | 600 req/min | 24h business hours (Mon–Fri, 08:00–18:00 CET/CEST) | Not available | Not available |
| **Enterprise** | Custom pricing | 5000 req/min | 1h for P1 outages (24/7 on-call) | Included (Okta / Entra ID) | Included |

## Prerequisites & Required Permissions

Both NordicPulse Cloud and IdP administrator permissions are required to create, modify, or test a SAML 2.0 connection. Support agents must never request a customer's IdP private signing key—only public Federation Metadata XML or the public X.509 certificate.

| Role | View / Edit SSO Config | Upload IdP Metadata XML | Toggle Enforce SSO | Dashboard / Portal Path |
|------|------------------------|-------------------------|--------------------|-------------------------|
| **Admin** | Yes (Enterprise only) | Yes | Yes | `Settings > Security > SSO` |
| **Operator** | No | No | No | Hidden (`403 Forbidden` via API) |
| **Viewer** | No | No | No | Hidden (`403 Forbidden` via API) |
| **IdP Admin** | Yes (in Okta / Entra ID) | Exports Metadata XML | N/A | Okta App Admin / Entra ID Cloud Application Administrator |

## Symptoms & Error Signatures

| UI Error String | HTTP Status | Internal Code | Probable Cause | Sample Log / JSON Signature |
|-----------------|-------------|---------------|----------------|-----------------------------|
| "Invalid Assertion Consumer Service URL (`SAML_ACS_MISMATCH`)." | `400 Bad Request` | `SAML_ACS_MISMATCH` / `E-1041` | Trailing slash, `http://`, or wrong/uppercase `<org-slug>` in IdP ACS URL | `{"error":"E-1041","code":"SAML_ACS_MISMATCH"}` |
| "Signature verification failed on SAML response." | `401 Unauthorized` | `E-1042` | Rotated or mismatched X.509 signing cert, or stale IdP metadata XML | `{"error":"E-1042","reason":"xml_signature_invalid"}` |
| "SAML audience restriction mismatch." | `400 Bad Request` | `E-1043` | IdP Audience URI / Identifier does not match `urn:nordicpulse:cloud:sp` | `{"error":"E-1043","expected":"urn:nordicpulse:cloud:sp"}` |
| "Invalid NameID format or email address missing." | `400 Bad Request` | `E-1044` | `NameID` not configured as `emailAddress` or maps to UPN/ID instead of email | `{"error":"E-1044","reason":"nameid_format_mismatch"}` |
| "SAML assertion timestamp outside allowed clock skew." | `401 Unauthorized` | `E-1045` | IdP server clock drifts >5 minutes from UTC (`NotBefore`/`NotOnOrAfter`) | `{"error":"E-1045","skew_seconds":392}` |

### Sample API Error Response (`E-1041`)

```json
{
  "error": {
    "code": "E-1041",
    "saml_code": "SAML_ACS_MISMATCH",
    "message": "Invalid Assertion Consumer Service URL. Expected https://app.nordicpulse.cloud/auth/saml/balticwind-eu/acs.",
    "request_id": "req_7c1d4a88e012",
    "timestamp": "2026-12-22T09:42:11Z"
  }
}
```

### Sample `np-saml-broker` Audit Log Lines

```text
2026-12-22T09:42:11Z level=ERROR service=np-saml-broker event=saml_acs_verify code=E-1041 saml_code=SAML_ACS_MISMATCH org_slug=balticwind-eu received_acs="https://app.nordicpulse.cloud/auth/saml/balticwind-eu/acs/" req_id=req_7c1d4a88e012
2026-12-22T09:48:03Z level=ERROR service=np-saml-broker event=saml_sig_verify code=E-1042 org_slug=balticwind-eu idp_entity="https://sts.windows.net/3a91c0b2-8f1d-4d45/" cert_fingerprint="sha256:9B:14:F2:..."
2026-12-22T09:53:27Z level=INFO service=np-saml-broker event=saml_login_ok org_slug=balticwind-eu user_hash=sha256:44a1...c80e mapped_role=Operator
```

## Diagnostic Checklist (Before Making Changes)

Complete these checks before modifying production SSO enforcement:

1. **Verify Enterprise plan and Admin role**: Confirm the workspace is on **Enterprise** (SSO is disabled on Free and Pro €99/month / €990/year) and the operator is an **Admin**.
2. **Verify exact ACS URL formatting**: Compare the IdP's ACS / Reply URL character-by-character against `https://app.nordicpulse.cloud/auth/saml/<org-slug>/acs`—no trailing slash, no `http://`, and exact lowercase `<org-slug>`.
3. **Verify Service Provider Entity ID**: Confirm the Audience URI / Identifier in Okta or Entra ID is exactly `urn:nordicpulse:cloud:sp`.
4. **Check `NameID` format and attribute mapping**: Ensure `NameID` uses `urn:oasis:names:tc:SAML:1.1:nameid-format:emailAddress` mapped to the user's primary corporate email.
5. **Compare X.509 certificate fingerprints**: Check whether the IdP recently rotated its signing certificate and whether the uploaded Federation Metadata XML matches the active certificate expiry date.
6. **Verify Entra ID Issuer / Entity ID**: Confirm the uploaded IdP Entity ID matches Entra ID's exact URI (`https://sts.windows.net/<tenant-id>/`).
7. **Confirm break-glass Admin protection**: Ensure at least one local Admin email is listed under `Settings > Security > SSO > Break-Glass Exclusions` **before** enabling **Enforce SSO**.

## Step-by-Step Resolution Procedures

### Procedure A (Standard Fix — Dashboard Setup & Metadata Repair)

1. Open `Settings > Security > SSO` as an Enterprise **Admin** and copy the exact **Entity ID** (`urn:nordicpulse:cloud:sp`) and **ACS URL** (`https://app.nordicpulse.cloud/auth/saml/<org-slug>/acs`).
2. In **Okta** (`Applications > NordicPulse Cloud > General > SAML Settings`) or **Microsoft Entra ID** (`Enterprise Applications > NordicPulse Cloud > Single sign-on > Basic SAML Configuration`), paste both values verbatim with **no trailing slash**.
3. Set **Name ID format** to `EmailAddress` (`urn:oasis:names:tc:SAML:1.1:nameid-format:emailAddress`) and configure the primary value as the user's email address (`user.email` / `user.mail`). Map optional claims only for `firstName`, `lastName`, and `groups`.
4. Download the latest **Federation Metadata XML** from the IdP (or copy the IdP Entity ID, SSO Login URL, and active public X.509 certificate), upload it under `Settings > Security > SSO > Identity Provider Configuration`, and click **Save Configuration**.
5. Add at least one local emergency Admin under **Break-Glass Exclusions**, click **Test SSO Connection** in an incognito browser tab, and confirm successful login **before** toggling **Enforce SSO**.

### Procedure B (Advanced / CLI or API Fix — Inspect Config, Upload Metadata & Check Events)

Enterprise Admins (5000 req/min API quota) can inspect SSO state, rotate IdP metadata XML, and query recent assertion failures directly via `https://api.nordicpulse.cloud/v1`.

1. **Inspect current SAML configuration:**

```bash
curl -sS -X GET \
  "https://api.nordicpulse.cloud/v1/orgs/org_5520/security/saml" \
  -H "Authorization: Bearer $NP_ADMIN_API_KEY" \
  -H "Accept: application/json"
```

Expected response (`200 OK`):

```json
{
  "org_id": "org_5520",
  "org_slug": "balticwind-eu",
  "sp_entity_id": "urn:nordicpulse:cloud:sp",
  "acs_url": "https://app.nordicpulse.cloud/auth/saml/balticwind-eu/acs",
  "idp_entity_id": "https://sts.windows.net/3a91c0b2-8f1d-4d45/",
  "cert_expires_at": "2027-11-15T00:00:00Z",
  "enforce_sso": false,
  "break_glass_count": 2
}
```

2. **Upload fresh IdP Federation Metadata XML after certificate rotation:**

```bash
curl -sS -X PUT \
  "https://api.nordicpulse.cloud/v1/orgs/org_5520/security/saml/metadata" \
  -H "Authorization: Bearer $NP_ADMIN_API_KEY" \
  -H "Content-Type: application/xml" \
  --data-binary @idp-federation-metadata.xml
```

Expected response (`200 OK`):

```json
{
  "updated": true,
  "idp_entity_id": "https://sts.windows.net/3a91c0b2-8f1d-4d45/",
  "cert_fingerprint_sha256": "9B:14:F2:08:C4:11:7A:...",
  "cert_expires_at": "2028-12-01T00:00:00Z"
}
```

3. **Review the last 10 SAML assertion events:**

```bash
curl -sS -X GET \
  "https://api.nordicpulse.cloud/v1/orgs/org_5520/security/saml/events?limit=10" \
  -H "Authorization: Bearer $NP_ADMIN_API_KEY"
```

### Procedure C (Alternative Workaround — Rollback & Zero-Downtime Cert Rotation)

1. **Emergency break-glass rollback**: If a bad metadata upload breaks login while **Enforce SSO** is enabled, have the designated break-glass Admin sign in with their local email/password (plus 2FA) at `https://app.nordicpulse.cloud/login`, toggle **Enforce SSO** off temporarily under `Settings > Security > SSO`, and verify normal login while troubleshooting the IdP.
2. **Staged dual-certificate rotation**: During planned Okta or Entra ID certificate renewal, upload the **new** metadata XML (containing both old and new signing certificates if supported by the IdP) at least 48 hours before switching the active signing key in the IdP, test sign-in, and then retire the expired certificate.

## Common Edge Cases & Pitfalls

1. **Trailing slash or uppercase `<org-slug>` causes `SAML_ACS_MISMATCH` (`E-1041`)**
   - *Root Cause*: `np-saml-broker` performs strict case-sensitive string equality on the ACS URL; `.../acs/` or `BalticWind-EU` fails validation immediately.
   - *Exact Fix*: Remove any trailing slash and match the exact lowercase `<org-slug>` displayed in `Settings > Security > SSO`.
2. **Unannounced IdP X.509 certificate rotation (`E-1042`)**
   - *Root Cause*: Okta or Entra ID automatically activates a new signing certificate while NordicPulse Cloud still holds only the old public cert.
   - *Exact Fix*: Download the fresh Federation Metadata XML from the IdP and re-upload it via `Settings > Security > SSO` or `PUT /v1/orgs/{org_id}/security/saml/metadata`.
3. **Microsoft Entra ID Entity ID mismatch causes silent login redirect loop**
   - *Root Cause*: Entra ID emits `https://sts.windows.net/<tenant-id>/` as the Issuer while administrators manually paste `https://login.microsoftonline.com/<tenant-id>/`.
   - *Exact Fix*: Re-upload the official Entra ID Federation Metadata XML directly instead of manually copying fields, ensuring the exact `sts.windows.net` Entity ID matches.
4. **Corporate proxy or privacy extension strips `RelayState` / SameSite cookie**
   - *Root Cause*: Cross-site POST redirect from the IdP to `/acs` drops the `np_saml_state` cookie if browser extensions or proxies block SameSite=None cookies, looping back to `/login`.
   - *Exact Fix*: Test in a clean incognito window and allowlist `app.nordicpulse.cloud` in corporate proxy cookie policies.
5. **IdP clock skew exceeds 5 minutes (`E-1045`)**
   - *Root Cause*: Self-hosted ADFS/SAML bridges drifting from NTP produce assertions with `NotBefore` timestamps in the future or already expired.
   - *Exact Fix*: Synchronize the IdP server clock via NTP to UTC; escalate to `iam-tier2` if backend assertion log timestamps are needed.
6. **EU GDPR attribute minimization in SAML claims**
   - *Root Cause*: Organizations configure overly broad IdP attribute statements sending phone numbers, home addresses, or employee IDs that NordicPulse Cloud does not need.
   - *Exact Fix*: Restrict SAML assertions strictly to `email` (`NameID`), `firstName`, `lastName`, and optional `groups` role-mapping claims.

## Customer Communication Templates

### Template 1: Asking Clarifying Questions

> Hello,
>
> I'd be glad to help resolve your SAML 2.0 SSO issue. Could you share a few details so we can pinpoint the exact mismatch?
> 1. Which Identity Provider are you using (Okta, Microsoft Entra ID, or another SAML 2.0 IdP)?
> 2. What is your exact workspace `<org-slug>` and the error message shown (for example, `SAML_ACS_MISMATCH` or signature verification failed)?
> 3. Was your IdP X.509 signing certificate recently rotated?
> 4. Do you currently have an active **break-glass Admin** excluded from SSO enforcement?
>
> Please do **not** send any private keys, passwords, or full unredacted user tokens.
>
> Best regards,  
> NordicPulse Cloud Support

### Template 2: Confirming Resolution

> Hello,
>
> Glad to confirm your SAML 2.0 SSO connection is working! To summarize, we resolved the issue by [correcting the ACS URL formatting / uploading the updated Federation Metadata XML / confirming your Entra ID Entity ID].
>
> As a best practice, please keep at least one local **break-glass Admin** excluded from SSO enforcement and set a calendar reminder 30 days before your IdP X.509 certificate expiry (`Settings > Security > SSO`).
>
> Best regards,  
> NordicPulse Cloud Support

## Tier 2 Escalation Runbook

Stop standard Tier 1 troubleshooting and escalate immediately if **any** of the following hard criteria apply:

- **Queue `iam-tier2` (Identity & Access Tier 2)**:
  - SAML assertion signature verification (`E-1042`) **continues to fail** immediately after freshly re-uploading the IdP Federation Metadata XML.
  - IdP server clock skew exceeds **5 minutes** (`E-1045`) and requires backend assertion log inspection.
  - An Enterprise organization accidentally locked out **all Admins** under **Enforce SSO** with zero functioning break-glass accounts.
- **Queue `sec-incident` (Security Incident Response Tier 2 — MANDATORY per `kb-12`)**:
  - Suspected forged SAML assertions, unauthorized IdP metadata changes, or compromised Identity Provider signing keys.

### Mandatory Diagnostic Attachment Checklist

- [ ] Organization ID (`org_...`), lowercase `<org-slug>`, and confirmation of **Enterprise** tier
- [ ] IdP vendor (Okta / Microsoft Entra ID / other) and IdP Entity ID string
- [ ] Exact error code (`SAML_ACS_MISMATCH`/`E-1041`–`E-1045`), `request_id`, and UTC timestamp
- [ ] Public X.509 certificate SHA-256 fingerprint and expiry date (**never** private keys)
- [ ] Confirmation whether metadata XML was freshly re-uploaded and test window used
- [ ] Break-glass Admin availability status and number of impacted users
- [ ] Redacted SAMLResponse XML snippet or sanitized HAR log summary (optional, if available)

## Related Internal Guides & Cross-References

- [01-password-reset-issues.md](./01-password-reset-issues.md) — Handling `E-1002` SSO-blocked password resets and break-glass exclusions.
- [02-2fa-lockout-recovery.md](./02-2fa-lockout-recovery.md) — Local TOTP vs. external IdP MFA recovery rules.
- [04-role-permissions.md](./04-role-permissions.md) — Admin, Operator, and Viewer permissions plus SAML group-to-role mapping.
- [11-sla-response-times.md](./11-sla-response-times.md) — Enterprise 1h P1 outage SLA and Priority Portal escalation rules.
- [12-escalation-gdpr-security.md](./12-escalation-gdpr-security.md) — Mandatory escalation rules for security incidents, GDPR requests, and legal threats.
