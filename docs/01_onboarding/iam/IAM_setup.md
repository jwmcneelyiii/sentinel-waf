# IAM setup documentaion

> NOTE: This documentation is currently maintained in-repo.
> It is expected to be extracted into a standalone docs repository
> before customer onboarding.

**customer_role_trust_policy.json**
- Goes on the customer-side role (in the customer AWS account).
- Trusts only your Sentinel execution role, and requires an ExternalId.

**customer_role_permissions_policy.json**
- Attach to the customer-side role.
- This is the actual least-privilege access for S3 log read + WAFv2 read + update specific IP/regex sets.

Replace:
<LOG_BUCKET_NAME>
<LOG_PREFIX> (no leading slash; include trailing slash if you want)
<IP_SET_ARN>
<REGEX_PATTERN_SET_ARN>
<WEB_ACL_ARN> (optional but useful for troubleshooting)
<SCOPE> is implied by the ARN (CLOUDFRONT vs REGIONAL)

**sentinel_execution_role_policy.json**
Attach to your SentinelWAFExecutionRole (instance profile role) in your account.