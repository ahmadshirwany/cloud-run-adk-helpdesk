---
id: kb-04
title: "Understanding Roles and Permissions (Admin, Operator, Viewer)"
category: "access-control"
tags: ["rbac", "permissions", "admin", "operator", "viewer", "403"]
escalation_level: "tier-1"
last_reviewed: "2026-12-01"
applies_to_tiers: ["Free", "Pro", "Enterprise"]
estimated_resolution_time: "5-15 minutes"
---

# Understanding Roles and Permissions (Admin, Operator, Viewer)

## Overview & Architecture Context

NordicPulse Cloud enforces least-privilege role-based access control (RBAC) across every workspace using three standard roles: **Admin**, **Operator**, and **Viewer**. When a user signs in or calls `https://api.nordicpulse.cloud/v1`, `np-auth-gateway` mints a signed RS256 access JWT embedding `org_id`, `role`, and fine-grained `scopes` loaded from `np-identity-store` (`europe-north1`). Every dashboard action and REST request is evaluated synchronously by `np-policy-engine` before touching telemetry, webhooks, or billing records.

Browser sessions cache role claims inside the access JWT for up to **60 minutes**. Consequently, changing a user's role in the dashboard updates `np-identity-store` immediately, but an already logged-in browser keeps its previous permissions until the user **signs out and signs back in** (or an Admin revokes their active sessions). API keys inherit an explicit fixed scope (`admin`, `operator`, or `viewer`) at creation time and never expand automatically.

| Plan Tier | Monthly / Annual Pricing | API Rate Limit | Support SLA | RBAC Roles Available | SAML Group-to-Role Sync |
|-----------|--------------------------|----------------|-------------|----------------------|-------------------------|
| **Free** | €0/month | 60 req/min | Community / best-effort | Admin, Operator, Viewer | Not available |
| **Pro** | €99/month or €990/year | 600 req/min | 24h business hours (Mon–Fri, 08:00–18:00 CET/CEST) | Admin, Operator, Viewer | Not available |
| **Enterprise** | Custom pricing | 5000 req/min | 1h for P1 outages (24/7 on-call) | Admin, Operator, Viewer | Supported (Okta / Entra ID) |

## Prerequisites & Required Permissions

Only an **Admin** can invite users, change roles, or generate Organization API keys. Check the user's current role under **`Settings > Organization > Users`** after verifying you are viewing the correct workspace in the top-left organization switcher.

| Capability | Admin | Operator | Viewer |
|------------|-------|----------|--------|
| View dashboards, live/historical telemetry, alert history | Yes | Yes | Yes |
| Acknowledge or silence IoT alerts | Yes | Yes | No |
| Provision / edit IoT gateways, sensors, dashboards, webhooks | Yes | Yes | No |
| Run bulk CSV telemetry imports (`Data > Import CSV`) | Yes | Yes | No |
| Create / revoke API keys (`Settings > Integrations > API Keys`) | Yes | No | No |
| Invite / remove users, reset 2FA, change RBAC roles | Yes | No | No |
| Manage billing, seats, and EU VAT invoices (`Settings > Billing`) | Yes | No | No |
| Configure SAML 2.0 SSO and security policies (`Settings > Security`) | Yes | No | No |

## Symptoms & Error Signatures

| UI Symptom / Error String | HTTP Status | Internal Code | Probable Cause | Sample Log / JSON Signature |
|---------------------------|-------------|---------------|----------------|-----------------------------|
| "You do not have permission to perform this action." *(greyed-out button or missing Billing/Security tab)* | `403 Forbidden` | `E-1061` | Assigned role (`Viewer` or `Operator`) lacks required permission | `{"error":"E-1061","required_role":"Admin","actual_role":"Operator"}` |
| "Forbidden: session role claim is out of date." | `403 Forbidden` | `E-1062` | Role updated within last 60 min; browser JWT still holds old role | `{"error":"E-1062","reason":"stale_jwt_role_claim"}` |
| "API key scope insufficient for this endpoint." | `403 Forbidden` | `E-1063` | Read-only `viewer` API key called `POST`/`PUT`/`PATCH`/`DELETE` | `{"error":"E-1063","key_scope":"viewer","method":"POST"}` |
| "Role change reverted by SAML group policy." | `409 Conflict` | `E-1064` | Enterprise SAML group claim overrode manual edit on next SSO login | `{"error":"E-1064","source":"saml_group_sync"}` |
| "Cannot remove or demote the last active Organization Admin." | `409 Conflict` | `E-1065` | Safeguard preventing zero-Admin orphaned workspaces | `{"error":"E-1065","active_admin_count":1}` |

### Sample API Error Response (`E-1061`)

```json
{
  "error": {
    "code": "E-1061",
    "message": "You do not have permission to perform this action. Required role: Admin.",
    "required_role": "Admin",
    "actual_role": "Operator",
    "request_id": "req_2e91f0a61b4d",
    "timestamp": "2026-12-22T10:08:31Z"
  }
}
```

### Sample `np-policy-engine` Audit Log Lines

```text
2026-12-22T10:08:31Z level=WARN service=np-policy-engine event=rbac_denied code=E-1061 org_id=org_6104 user_hash=sha256:7d1e...42aa method=GET path=/v1/orgs/org_6104/billing/invoices role=Operator req_id=req_2e91f0a61b4d
2026-12-22T10:11:04Z level=WARN service=np-policy-engine event=rbac_denied code=E-1063 org_id=org_6104 key_id=key_92aa method=POST path=/v1/telemetry/batch scope=viewer
2026-12-22T10:14:22Z level=INFO service=np-policy-engine event=role_updated org_id=org_6104 target_user_hash=sha256:7d1e...42aa old_role=Operator new_role=Admin actor_role=Admin
```

## Diagnostic Checklist (Before Making Changes)

Walk through each verification step before changing a user's permissions:

1. **Check the active workspace**: Confirm the user is viewing the intended organization in the top-left switcher—roles are isolated per workspace.
2. **Verify current role assignment**: Ask an Admin to check the user's exact role (`Admin`, `Operator`, or `Viewer`) in `Settings > Organization > Users`.
3. **Check whether the role changed recently**: If promoted within the last 60 minutes, confirm whether the user completed a full **Sign Out** and **Sign In** (not just a page reload).
4. **Inspect API key scope (if API `403`)**: Check `Settings > Integrations > API Keys` to verify the token used by the script has the required scope (`admin`, `operator`, or `viewer`).
5. **Check Enterprise SAML group mapping**: On Enterprise plans, verify whether `Settings > Security > SSO > Group Mapping` is active—IdP groups override manual role edits on next SSO sign-in.
6. **Confirm plan-tier feature eligibility**: Ensure the user is not hitting a plan gate (e.g., trying to open Enterprise-only SAML SSO settings on Free or Pro €99/month / €990/year).
7. **Verify Admin roster count**: Before demoting or removing an Admin, confirm at least one other active Admin remains (`E-1065`).

## Step-by-Step Resolution Procedures

### Procedure A (Standard Fix — Dashboard Role Update & Session Refresh)

1. Have an existing **Admin** sign in to `https://app.nordicpulse.cloud` and navigate to `Settings > Organization > Users`.
2. Locate the affected user row, click **Actions > Change Role**, select the least-privileged role needed (`Admin`, `Operator`, or `Viewer`), and click **Save Changes**.
3. Verify the updated role badge renders immediately in the Users table.
4. Instruct the affected user to click their profile avatar → **Sign Out**, close any duplicate tabs, and **Sign In** again so `np-auth-gateway` mints a fresh JWT containing the new role claim.
5. Have the user retry the previously blocked tab or action (for example, `Data > Import CSV` for Operators or `Settings > Billing` for Admins).

### Procedure B (Advanced / CLI or API Fix — Inspect, Update Role & Revoke Stale Sessions)

An **Admin** using an Admin-scoped API key can audit a user's RBAC binding, update their role, and force-revoke stale JWT sessions immediately.

1. **Inspect the user's current role record:**

```bash
curl -sS -X GET \
  "https://api.nordicpulse.cloud/v1/orgs/org_6104/users/usr_3308" \
  -H "Authorization: Bearer $NP_ADMIN_API_KEY" \
  -H "Accept: application/json"
```

Expected response (`200 OK`):

```json
{
  "user_id": "usr_3308",
  "email": "operator@deltagrid.nl",
  "role": "Operator",
  "role_source": "manual",
  "status": "active",
  "jwt_issued_at": "2026-12-22T09:30:00Z"
}
```

2. **Update the user's role to `Admin` (or `Operator` / `Viewer`):**

```bash
curl -sS -X PATCH \
  "https://api.nordicpulse.cloud/v1/orgs/org_6104/users/usr_3308/role" \
  -H "Authorization: Bearer $NP_ADMIN_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{ "role": "Admin", "reason": "promoted_to_billing_backup_admin" }'
```

Expected response (`200 OK`):

```json
{
  "user_id": "usr_3308",
  "previous_role": "Operator",
  "role": "Admin",
  "updated_at": "2026-12-22T10:14:22Z"
}
```

3. **Force-revoke cached browser sessions so the new role takes effect immediately on next login:**

```bash
curl -sS -X POST \
  "https://api.nordicpulse.cloud/v1/orgs/org_6104/users/usr_3308/sessions/revoke" \
  -H "Authorization: Bearer $NP_ADMIN_API_KEY"
```

### Procedure C (Alternative Workaround — API Key Scopes & SAML Group Mapping)

1. **API `403` errors (`E-1063`)**: API key scopes are immutable once issued. Have an **Admin** open `Settings > Integrations > API Keys`, create a new key with the required scope (`operator` for telemetry ingestion/webhooks or `admin` for user/billing automation), update the client environment variable, and revoke the old key.
2. **Enterprise SAML group-mapping override (`E-1064`)**: Do not rely on manual edits in NordicPulse Cloud when SAML group sync is active. Instead, ask the customer's Okta or Entra ID administrator to add the user to the mapped group (`nordicpulse-admins`, `nordicpulse-operators`, or `nordicpulse-viewers`), then have the user sign out and sign back in via **Continue with SSO**.

## Common Edge Cases & Pitfalls

1. **60-minute JWT cache ignores hard browser refresh (`E-1062`)**
   - *Root Cause*: Pressing `Ctrl+Shift+R` reloads UI assets but reuses the existing RS256 access token containing the old `role` claim.
   - *Exact Fix*: Perform a full **Sign Out** and **Sign In** (or call `POST /sessions/revoke` via Procedure B).
2. **Multi-organization role isolation**
   - *Root Cause*: A user who is an **Admin** in a personal Free sandbox workspace assumes those permissions carry over into a corporate Pro or Enterprise workspace where they are only a **Viewer**.
   - *Exact Fix*: Verify the selected workspace name in the top-left org switcher and confirm the user's role independently inside the target organization.
3. **Enterprise SAML group claim overwrites manual role edits (`E-1064`)**
   - *Root Cause*: On SSO login, `np-saml-broker` re-evaluates the `groups` assertion and resets the user's role back to the mapped group.
   - *Exact Fix*: Update group membership inside Okta or Microsoft Entra ID rather than editing the role manually in NordicPulse Cloud.
4. **Read-only `viewer` API key used for ingestion or webhook scripts (`E-1063`)**
   - *Root Cause*: Engineers reuse a monitoring dashboard token to run `POST /v1/telemetry/batch` or `POST /v1/webhooks`.
   - *Exact Fix*: Generate a dedicated `operator`-scoped API key under `Settings > Integrations > API Keys` and revoke/rotate unnecessary broad keys.
5. **Last active Admin safeguard (`E-1065`)**
   - *Root Cause*: Trying to remove or demote the sole remaining Admin throws `409 Conflict` to prevent orphaned billing and security control.
   - *Exact Fix*: Promote a trusted colleague to **Admin** first, then demote or remove the departing user.
6. **EU GDPR least-privilege audit compliance**
   - *Root Cause*: Teams attempt to grant **Admin** broadly so developers can run CSV imports or silence alerts, unnecessarily exposing EU VAT invoices and user PII.
   - *Exact Fix*: Assign the **Operator** role instead—Operators can manage gateways, sensors, webhooks, alerts, and CSV imports without accessing billing or user PII.

## Customer Communication Templates

### Template 1: Asking Clarifying Questions

> Hello,
>
> I'd be happy to help troubleshoot the permission error. Could you confirm a few quick details?
> 1. Which workspace/organization are you viewing in the top-left switcher, and which exact action or tab returns `403 Forbidden`?
> 2. What role does an Admin currently see for your account under **Settings > Organization > Users** (`Admin`, `Operator`, or `Viewer`)?
> 3. If your role was recently updated, have you tried fully signing out and signing back in?
> 4. Are you seeing this error in the web dashboard or via an API script (and if API, which key scope is configured)?
>
> Please do **not** share raw API keys or passwords.
>
> Best regards,  
> NordicPulse Cloud Support

### Template 2: Confirming Resolution

> Hello,
>
> Glad to hear access is working now! To summarize, we resolved the `403 Forbidden` issue by [updating your role to Operator/Admin / refreshing your browser session after the role change / updating your SAML group assignment / issuing a properly scoped API key].
>
> For security and GDPR least-privilege hygiene, we recommend assigning **Viewer** for read-only dashboards, **Operator** for day-to-day IoT management, and **Admin** only for billing, SSO, and user management.
>
> Best regards,  
> NordicPulse Cloud Support

## Tier 2 Escalation Runbook

Stop standard Tier 1 troubleshooting and escalate immediately if **any** of the following hard criteria apply:

- **Queue `iam-tier2` (Identity & Access Tier 2)**:
  - A user continues receiving `403 Forbidden` (`E-1061` / `E-1062`) **after** an Admin confirms the correct role **and** the user completes a full sign-out/sign-in cycle (or session revocation).
  - Enterprise SAML group-to-role claims fail to map correctly despite valid group names in the IdP (suspected `np-saml-broker` mapping bug).
  - An organization has **zero active Admin accounts** remaining (e.g., sole Admin left the company) and requires verified ownership reassignment.
- **Queue `sec-incident` (Security Incident Response Tier 2 — MANDATORY per `kb-12`)**:
  - A customer reports **unauthorized privilege escalation** (e.g., a user unexpectedly gained Admin access without approval or audit log authorization).

### Mandatory Diagnostic Attachment Checklist

- [ ] Organization ID (`org_...`), workspace slug, and plan tier (`Free`, `Pro`, `Enterprise`)
- [ ] Affected User ID (`usr_...`) and exact email address
- [ ] Expected role vs. actual role shown in `Settings > Organization > Users`
- [ ] Confirmation that a full sign-out/sign-in was completed (with UTC timestamp)
- [ ] Failing HTTP method, API endpoint path (or dashboard tab), error code (`E-1061`–`E-1065`), and `request_id`
- [ ] If API request: key ID (`key_...`) and scope (**never** the raw Bearer token)
- [ ] If Enterprise SSO: confirmation whether SAML group-to-role mapping is enabled and exact IdP group name

## Related Internal Guides & Cross-References

- [01-password-reset-issues.md](./01-password-reset-issues.md) — Resolving login lockouts and email reset issues.
- [02-2fa-lockout-recovery.md](./02-2fa-lockout-recovery.md) — Peer Admin 2FA resets and sole-Admin identity verification rules.
- [03-sso-saml-setup.md](./03-sso-saml-setup.md) — Configuring Okta/Entra ID SAML 2.0 SSO and group assertions.
- [06-plan-upgrades-seats.md](./06-plan-upgrades-seats.md) — Seat management and prorated billing after adding or removing users.
- [10-csv-import-errors.md](./10-csv-import-errors.md) — Bulk CSV telemetry imports (requires Operator or Admin role).
- [12-escalation-gdpr-security.md](./12-escalation-gdpr-security.md) — Mandatory escalation rules for security incidents, GDPR requests, and legal threats.
