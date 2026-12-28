---
id: kb-09
title: "Troubleshooting Webhook Delivery Errors (E-4092 and E-4011)"
category: "integrations"
tags: ["webhooks", "e-4092", "e-4011", "tls", "hmac", "signature"]
escalation_level: "tier-1"
---

# Troubleshooting Webhook Delivery Errors (E-4092 and E-4011)

NordicPulse Cloud sends real-time IoT alert and device lifecycle events to customer HTTPS endpoints via signed webhooks. Most failed deliveries stem from TLS certificate chain issues (**`E-4092`**) or HMAC-SHA256 signature verification mismatches (**`E-4011`**).

## Symptoms

In **Settings → Integrations → Webhooks → Delivery Logs**, outbound events show status `FAILED` alongside specific error codes:
- **`E-4092`**: *"Webhook TLS certificate expired or untrusted chain"* — NordicPulse Cloud aborted the HTTPS handshake before sending the payload.
- **`E-4011`**: *Invalid HMAC signature* — the customer's receiving server rejected the request (typically HTTP `401`/`403`) or logged a mismatch when validating the `X-NordicPulse-Signature` header.

After repeated consecutive delivery failures, NordicPulse Cloud temporarily pauses the webhook and emails Org Admins.

## Step-by-Step Resolution

1. Open **Settings → Integrations → Webhooks**, select the failing endpoint, and inspect the exact error code and timestamp in **Delivery Logs**.
2. For **`E-4092`** (*Webhook TLS certificate expired or untrusted chain*): confirm the receiver's TLS certificate is not expired, is issued by a publicly trusted Certificate Authority (self-signed certificates are rejected), and serves the **full certificate chain** including all intermediate CA certificates. Verify the endpoint externally with `openssl s_client -connect <host>:443 -showcerts` or an SSL Labs check.
3. For **`E-4011`** (*Invalid HMAC signature*): confirm your server computes HMAC-SHA256 over the **exact raw request body bytes** (UTF-8) using the active webhook signing secret shown in **Settings → Integrations → Webhooks → Signing Secret**, and compares the resulting hex digest against the `X-NordicPulse-Signature` header using a constant-time comparison function.
4. Check for JSON middleware pitfalls: parsing the body into an object and re-serializing with `JSON.stringify` changes key order or whitespace, breaking the HMAC digest and causing `E-4011`. Also confirm the secret in your environment matches the current value if you recently clicked **Rotate Secret**.
5. After fixing the TLS chain or signature handler, click **Send Test Event** in the webhook settings and verify an HTTP `2xx` response appears in Delivery Logs before re-enabling the webhook.

## Common Edge Cases

Some reverse proxies and Kubernetes ingress controllers pass leaf certificates cleanly to browsers (which cache missing intermediate CAs) while failing strict server-side TLS clients with **`E-4092`**. Similarly, webhook secret rotation keeps the previous secret valid only during a 24-hour grace period; endpoints hardcoding an older secret suddenly begin throwing **`E-4011`** once that window expires. Failed webhook events automatically retry with exponential backoff up to 5 times over 24 hours before marking the endpoint degraded.

## When to Escalate to Tier 2

Escalate to **Platform/API Tier 2** (`integrations-tier2`) if a customer's webhook endpoint passes strict external TLS chain verification (valid public CA, non-expired, complete intermediates) yet NordicPulse Cloud still logs **`E-4092`**, if an **`E-4011`** mismatch reproduces even after verifying raw payload bytes and the active signing secret, or if an Enterprise customer requires static outbound egress IP ranges for firewall allowlisting.
