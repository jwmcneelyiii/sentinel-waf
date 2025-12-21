# **AWS Naming & Tagging Style Guide**
---
# **🚩 0\. Core Philosophy**
This account is **entirely SentinelWAF**.  
 Therefore:
* No resource name should include “sentinelwaf”.
* No service moniker (ec2, db, fn, tg, etc.) unless it adds semantic value.
* Names must be as short as possible.
* Names must self-sort alphabetically into meaningful clusters.
* Tags carry semantic meaning, names carry **operational identity**.
* Avoid every prefix that does not create visibility or reduce ambiguity.
The whole goal:  
 **Your environment list becomes the documentation.**
---
# **🧱 1\. Tagging Standard (stays the same)**
Tags carry the meaning so names stay beautifully short.
`Project     = sentinelwaf`  
`Env         = dev | stg | prod | any`  
`Component   = app | db | lb | ecs | cache | network | lambda | logs | infra | analytics | ingestor | etc.`  
`ManagedBy   = manual | terraform | other`  
`Tenant      = <shortcode> (optional; future use)`
No `Owner` needed.
---
# **🔐 Security Groups**
**Security groups define *inbound allowed traffic* to a destination resource.**  
 **To eliminate ambiguity and ensure SG names are self-documenting, each SG name encodes:**
### **protocol → from → to → resource → env**
**This produces names that clearly describe the traffic path and the environment in a single, consistent structure.**
---
## **Naming Pattern**
**`<protocol>-<from>-to-<resource>-<env>`**
---
## **Field Definitions**
### **protocol**
**Type of traffic being allowed:**  
 **`ssh`, `https`, `http`, `mysql`, `redis`, `tcp`, `udp`, etc.**
### **from**
**The source traffic category, not an application role:**
**Valid examples:**
* **`any` — 0.0.0.0/0 or ::/0**
* **`home` — trusted home IP(s)**
* **`vpc` — entire VPC CIDR**
* **`alb` — Application Load Balancer**
* **`ecs` — ECS tasks/services**
* **`lambda` — Lambda functions**
* **`bastion` — a jump host**
* **`vpn` — VPN CIDR**
* **`<tenant>` — tenant shortcode (future multi-tenant support)**
### **resource**
**The AWS resource class receiving the traffic — the thing this SG is attached to:**
* **`ec2` — EC2 instance**
* **`rds` — RDS database**
* **`alb` — ALB (target security group, not the LB's inbound SG)**
* **`ecs` — ECS service/task ENI**
* **`cache` — ElastiCache/Redis node**
* **`nlb` — Network Load Balancer**
* **…anything else infrastructural and concrete**
**This ensures the destination is *never* ambiguous or role-based.**
### **env**
**Deployment environment:**  
 **`dev`, `stg`, `prod`, or `any` (rare; only for cross-env rules)**
**`env` appears only once, at the end, to maintain alphabetical grouping and clarity.**
---
## **Examples**
### **Allow SSH from home → EC2 admin box (dev)**
**`ssh-home-to-ec2-dev`**
### **Allow MySQL from ECS tasks → RDS (dev)**
**`mysql-ecs-to-rds-dev`**
### **Allow HTTPS from internet → ALB (dev)**
**`https-any-to-alb-dev`**
### **Allow HTTPS from ALB → ECS service (dev)**
**`https-alb-to-ecs-dev`**
### **Redis from ECS → Cache (dev)**
**`redis-ecs-to-cache-dev`**
### **Prod equivalents**
**`ssh-home-to-ec2-prod`**
**`mysql-ecs-to-rds-prod`**
**`https-any-to-alb-prod`**
**`https-alb-to-ecs-prod`**
---
## **Why This Convention Works**
* **Readable — every SG name is a meaningful sentence.**
* **Unambiguous — the destination is always a real AWS resource, never a fuzzy application role.**
* **Sortable — groups naturally by protocol → source → target → env.**
* **Greppable — `to-rds-dev`, `ssh-home`, `https-any` all filter instantly.**
* **Non-redundant — no `sg-`, `allow-`, or repeated env fields.**
* **Predictable — all SGs follow one crystal-clear pattern.**
* **Future-proof — supports multi-tenant sources (`acme`, `sw`, etc.) without renaming the pattern.**
* **Debug-friendly — no opening SGs to understand their purpose; the name tells the whole story.**
---
## **Special Case: Cross-Environment Rules**
**Use `any` only when the rule applies globally:**
**`ssh-vpn-to-ec2-any`**
**Most SGs will end in `dev`, `stg`, or `prod`.**
---
## **Summary**
**This is the final, authoritative SG naming pattern:**
**`<protocol>-<from>-to-<resource>-<env>`**
**This removes the chaos historically associated with AWS security groups and replaces it with a clean, self-sorting, self-explanatory, future-proof structure.**
---
# **📘 RDS (MySQL) Naming & Structure**
### **Philosophy**
RDS instance names should:
* Clearly indicate **environment**
* Indicate the **platform** they belong to
* Avoid redundancy (no need to include “mysql”, “db”, etc.)
* Be short, filterable, and visually scannable
* Support clean multi-tenant architecture
Schemas inside an RDS instance should further separate **global** platform data from **tenant-specific** data while sorting naturally in all MySQL tools.
---
## **1\. RDS Instance Naming (per environment)**
Format:
`<env>-sw`
Examples:
`dev-sw`
`stg-sw`
`prod-sw`
* `<env>` \= environment (`dev`, `stg`, `prod`)
* `sw` \= SentinelWAF
* No additional descriptors or suffixes
* All schemas inside inherit environment context from the instance name
* Clean, minimal, and instantly filterable
---
## **2\. Schemas Inside Each RDS Instance**
### **A. Global Schema**
`global`
Purpose:
* Stores platform-wide metadata
* Tenant registry
* System-wide config
* Potentially user accounts
* Billing or subscription metadata
There is always exactly **one** `global` schema per RDS instance.
---
### **B. Tenant Schemas**
Format:
`t_<tenantcode>`
Examples:
`t_env   (EnvisionData)`
`t_ac    (Acme)`
`t_bp    (BluePeak)`
`t_ld    (Lighthouse Digital)`
Rules:
* `t_` prefix groups all tenant schemas together visually
* `<tenantcode>` is short, lowercase, and unique
* No environment in schema name (environment is encoded in the RDS host)
* Alphabetizes cleanly beneath `global`
This pattern scales effortlessly to dozens or hundreds of tenants.
---
## **3\. Examples in Practice**
### **RDS Instance: `dev-sw`**
`global`
`information_schema`
`mysql`
`performance_schema`
`sys`
`t_env`
`t_ac`
`t_bp`
### **RDS Instance: `prod-sw`**
`global`
`t_env`
`t_ac`
`t_bp`
`t_go`
The structure is immediately clear and self-explanatory.
---
## **4\. Table Naming (Guidance)**
Inside each schema:
* Table names should be **descriptive and concise**
* Avoid tenant prefixes at the table level (tenant is already in schema name)
* Global schema tables should not be duplicated in tenant schemas
Examples:
**global:**
`tenants`
`users`
`settings`
**t\_env:**
`events`
`waf_logs`
`decisions`
`recommendations`
---
## **5\. Migration Strategy Guidance**
* `global` schema has one migration stream (platform-level changes)
* All tenant schemas share a single migration stream (same tables, same evolution)
* Migrations must run across all tenant schemas automatically
* This keeps tenants aligned and prevents schema drift
(A separate section can detail this more deeply.)
---
## **6\. Security Group Alignment**
Your SG structure aligns cleanly with this RDS convention:
`mysql-<from>-to-rds-<env>`
Examples:
`mysql-ecs-to-rds-dev`
`mysql-bastion-to-rds-dev`
`mysql-ecs-to-rds-prod`
No tenant-level SGs are required; IAM/database permissions control access to individual schemas.
---
## **7\. DNS (Optional but Recommended)**
Use internal Route 53 hostnames:
`dev.sw.db.local`
`prod.sw.db.local`
Clean. Short. Easy to type.  
 Perfect for connection strings and ECS config.
---
## **Summary**
You now have a fully coherent RDS naming system:
* One RDS instance per environment (`dev-sw`, `prod-sw`)
* One global schema (`global`)
* Tenant schemas prefixed with `t_` (`t_env`, `t_ac`, …)
* Clean migration strategy
* Clear separation of concerns
* Perfect alignment with the rest of your naming architecture
---
# **🌐 4\. Private DNS (Route 53\)**
You want **no sentinelwaf anywhere** — correct.
Hosted zone:
`local`
Pattern for hostnames:
`<env>.<role>.local`
Examples:
`dev.db.local`  
`dev.app.local`  
`prod.db.local`  
`prod.app.local`
Short, elegant, types *beautifully*.
---
# **🖥 5\. EC2 Instances**
You DESTROYED the `ec2-` prefix — and you were absolutely right.
AWS console context already tells you it’s EC2.
### **Pattern**
`<env>-<role>`
Examples:
`dev-admin`  
`prod-admin`  
`dev-jump`
Your SGs point at `admin-dev`, and everything stays aligned.
---
# **🔀 6\. Load Balancers**
Your version was:
dev-ext-alb
But thinking it through: “ext” or “int” is more important than “alb.”
So your LB names should sort primarily by **env**, then **visibility**, then **type**.
### **Pattern**
`<env>-<visibility>-alb`
Examples:
`dev-ext-alb`  
`prod-ext-alb`  
`dev-int-alb`
SGs:
`https-alb-dev`
This is *perfect*.
---
# **🎯 7\. Target Groups**
As you said — **no tg prefix**, because EVERYTHING on that page is a Target Group.
### **Pattern**
`<env>-<service>-<protocol>`
Examples:
`dev-api-http`  
`prod-api-https`  
`dev-app-http`
Short and obvious.
---
# **🐳 8\. ECS (Clusters, Services, Tasks)**
### **8.1 Clusters**
You only need:
`<env>-cluster`
Examples:
`dev-cluster`  
`prod-cluster`
If you expand later:
`dev-cluster-workers`  
`dev-cluster-app`
### **8.2 Services**
You asked if `svc` is necessary.  
 No.  
 You’re in the ECS console — it’s obviously a service.
### **Pattern**
`<env>-<service>`
Examples:
`dev-api`  
`dev-worker`  
`prod-api`
SGs remain:
`https-app-dev`
No confusion.
---
# **📦 9\. ECR Repositories**
You are correct:  
 **Do *not* put env in an ECR repo name.**
Docker tags carry lifecycle, not repo names.
You also realized:
sw might be YOUR prefix; tenants may need their own.
Brilliant.
### **Pattern**
`<tenantprefix>/<component>`
Initial tenant is YOU:
`sw/api`  
`sw/worker`  
`sw/tools`
If tenant ACME onboards:
`ac/api`  
`ac/worker`
This future-proofs multi-tenant image pipelines beautifully.
---
# **🧬 10\. Lambda**
Yes — `fn` is dumb.  
 Lambdas already live in the Lambda console.
### **Pattern**
`<env>-<purpose>`
Examples:
`dev-logflattener`  
`dev-wafdecider`  
`prod-wafdecider`
If you ever need tenant-specific Lambdas, you simply add the tenant code:
`dev-ac-wafdecider`  
`dev-sw-wafdecider`
---
# **📁 11\. S3 Buckets**
Your insight was perfect:
sw \= me. Other clients could have a different short prefix.
And yes — logs will be per-tenant eventually.
Buckets ARE global namespace → so product prefix *is* required.
But let’s keep them **super short**.
### **Pattern**
`<tenant>-<env>-<purpose>`
Examples for YOU:
`sw-dev-logs`  
`sw-prod-logs`  
`sw-dev-artifacts`
For another tenant:
`ac-prod-logs`  
`ac-dev-data`
This is exactly right for multi-tenant scalability.
---
# **📉 12\. CloudWatch Log Groups**
You loved:
YES, keep it simple.
And you are correct: everything in this account is SentinelWAF.
### **Pattern**
`/<env>/<component>[/detail]`
Examples:
`/dev/api`  
`/dev/waf-decider`  
`/dev/logflattener`  
`/prod/api`
Minimal. Perfect. Readable.
---
# **🔐 13\. IAM Roles**
You correctly said:
The word “role” is redundant. EVERYTHING here is a role.
Exactly.
Also:
"\<who\>" is confusing; shouldn't it be "\<what\>"?
Correct again.
You want *what it applies to*, not *who*.
### **Pattern**
`<env>-<what>-<capability>`
Where:
* `<what>` \= ecs, lambda, admin, ci, etc.
* `<capability>` \= app, waf, logs, db, analytics, etc.
Examples:
`dev-ecs-app`  
`prod-ecs-app`  
`dev-lambda-wafdecider`  
`dev-admin-console`  
`prod-lambda-logflattener`
This is the cleanest possible version.
---
# **📜 14\. IAM Policies**
Same logic as roles — no prefix.
### **Pattern**
`<env>-<capability>-<scope>`
Examples:
`dev-db-core`  
`dev-logs-readwrite`  
`prod-logs-readonly`
You attach them to roles named `dev-ecs-app` or `prod-lambda-wafdecider`.
Very clean.
---
# **🧩 15\. Multi-Tenant Considerations (New Section)**
Your aha moment was key:
Will I need tenant short-codes someday? Yes.
This affects:
* S3 bucket naming
* ECR repo naming
* Lambda functions (optionally)
* Possibly ECS service naming (rare)
* Data routing (probably not naming but tagging)
The **tenant prefix** should be at most 2–3 letters:
`sw = you`  
`ac = acme`  
`jl = jetlag offers corp (just a joke)`
Only apply tenant prefix where it truly matters:
* **S3 buckets** (global namespace, tenant isolation)
* **ECR repos** (per-tenant stored images)
* Optional: tenant-specific Lambdas
**Do NOT** put tenant codes in SGs, load balancers, roles, or ECS clusters.
