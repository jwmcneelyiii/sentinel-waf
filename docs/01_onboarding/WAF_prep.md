# SentinelWAF — Customer Onboarding Preparation

This document defines the **required preparation steps** to be completed **in the customer AWS account** before creating the SentinelWAF IAM integration role.

**Do not start with IAM.**  
IAM configuration depends on concrete WAF and logging resources created first.

---

## Order of Operations

1. Create required WAF resources (IP set, regex pattern set, rules)
2. Confirm WAF logging destination (S3 bucket + prefix)
3. Create SentinelWAF IAM integration role

---

## 1. WAF Resource Preparation

All steps in this section are performed in **AWS WAF (customer account)**.

### 1.1 Select WAF Scope

Choose the scope used by the protected application:

- `CLOUDFRONT` (global)
- `REGIONAL` (ALB / API Gateway / AppSync)

**All resources below must use the same scope.**

---

### 1.2 Create IP Set

Create an IP set that SentinelWAF will manage automatically.

- **Name:** `SentinelWAF-AutoBlock-IPSet`
- **Scope:** same as WebACL
- **IP version:** IPv4 (IPv6 optional)
- **Initial addresses:** empty

SentinelWAF will add and remove entries dynamically.

---

### 1.3 Create Regex Pattern Set

Create a regex pattern set for automated blocking.

- **Name:** `SentinelWAF-AutoBlock-RegexSet`
- **Scope:** same as IP set
- **Initial patterns:** empty

---

### 1.4 Add WAF Rules

In the existing WebACL, add the following rules.

**Rule: IP Set**
- Match type: IP set
- IP set: `SentinelWAF-AutoBlock-IPSet`
- Action: `COUNT` (recommended initially) or `BLOCK`

**Rule: Regex Pattern Set**
- Match type: Regex pattern set
- Regex set: `SentinelWAF-AutoBlock-RegexSet`
- Action: `COUNT` (recommended initially) or `BLOCK`

**Rule order (top → bottom):**
1. AWS managed rules
2. SentinelWAF IP set rule
3. SentinelWAF regex rule
4. Existing catch-all allow rule

SentinelWAF rules must execute **before** any final allow rule.

---

### 1.5 Confirm Catch-All Rule

Verify the WebACL includes a final rule that allows all remaining traffic to prevent unintended default blocking.

---

## 2. WAF Logging Configuration

SentinelWAF requires **read-only access** to WAF logs stored in S3.

### 2.1 Verify Logging Is Enabled

In AWS WAF:
- Open the WebACL
- Confirm logging is enabled
- Identify the destination S3 bucket

---

### 2.2 Identify Bucket and Prefix

Example log object path:
s3://my-waf-logs/waf/cloudfront/AWSLogs/123456789012/...


From this:

- **Bucket name:** `my-waf-logs`
- **Log prefix:** `waf/cloudfront/`

The prefix is everything *inside the bucket* before the log files.

---

### 2.3 Confirm Logs Exist

Verify that:
- Log objects exist in S3
- Timestamps correspond to recent traffic

If logs are missing, resolve logging before continuing.

---

## 3. IAM Integration Role (Create Last)

Only after Sections 1 and 2 are complete should IAM be configured.

At this point you will have:
- IP set ARN
- Regex pattern set ARN
- Log bucket name
- Log prefix

These values are required to create:
- Trust policy (with External ID)
- Permissions policy (least privilege)

IAM setup is fast and deterministic once these inputs exist.

---

## Preparation Checklist

- [ ] IP set created
- [ ] Regex pattern set created
- [ ] WAF rules reference both sets
- [ ] Rule ordering verified
- [ ] Catch-all allow rule confirmed
- [ ] WAF logging enabled
- [ ] S3 bucket name identified
- [ ] S3 log prefix identified
- [ ] Logs present in S3

Only after this checklist is complete should the SentinelWAF IAM role be created.