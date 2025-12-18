# SentinelWAF Integration Smoketest
*Audience:** SentinelWAF operator  
**Last updated:** 2025-03-xx  
**Purpose:** Verify required AWS resources and permissions before ingestion

This script validates a **full end-to-end SentinelWAF integration** for a single customer environment.

It is intentionally simple, loud, and manual.  
If this script succeeds, the SentinelWAF ↔ customer integration is *real*.

---

## What this smoketest proves

When successful, this script confirms:

- Sentinel infrastructure credentials are working (EC2 IMDS / execution role)
- Cross-account `sts:AssumeRole` works (trust + ExternalId + permissions)
- Sentinel can read the customer WebACL logging configuration
- Sentinel can read **and update**:
  - IPv4 IPSet
  - IPv6 IPSet
  - RegexPatternSet
- Updates are safe when sets are empty (no-op writes)

This is the **minimum viable proof** required before enabling real enforcement.

---

## When to run this

Run this script:

- After the customer has:
  - Created the WebACL
  - Enabled WAF logging (Firehose → S3)
  - Created Sentinel-managed IP/regex sets
  - Created the cross-account IAM role
- Before:
  - Writing ingestion pipelines
  - Enabling automated blocking
  - Declaring onboarding “done”

You should also re-run it any time:
- IAM policies are modified
- ExternalId is rotated
- A new environment is added

---

## Safety model

- **Read-only by default**
- Optional **no-op updates** only when explicitly enabled
- Empty IP / regex sets block nothing

This script is safe to run against production WAFs.

---

## How to use

### 1. Copy the script
This script is intended to be **copied per customer/environment**, not centrally configured.

Do **not** commit real secrets.

### 2. Edit the config block at the top

You must set:

- `CUSTOMER_ROLE_ARN`  
  IAM role in the **customer account** that Sentinel assumes

- `EXTERNAL_ID`  
  Shared secret configured in the customer role trust policy

- `WEB_ACL_ARN`  
  CloudFront or Regional WebACL ARN

- `S3_BUCKET` / `S3_PREFIX`  
  Where WAF logs are delivered

Optional (but recommended once known):

- `IPSET_V4_ARN`
- `IPSET_V6_ARN`
- `REGEX_SET_ARN`

### 3. Run from Sentinel infrastructure

This script must be run from Sentinel infrastructure (e.g. EC2) using
the Sentinel execution role.

```bash
./sentinelwaf_smoketest.py
