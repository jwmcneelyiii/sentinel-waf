# **Black-Box Coding & Runtime Contracts**
*(Canonical engineering contract for SentinelWAF jobs and libraries)*
**Location:** `docs/02_architecture/sentinelwaf_black_box_contracts.md`  
 **Status:** Canonical  
 **Audience:** Developers, reviewers, future maintainers, due diligence
---
## **0\. Purpose**
This document defines the **non-negotiable black-box contracts** of SentinelWAF.
It answers one question only:
*“How must code behave in order to be considered correct in this system?”*
It intentionally avoids implementation detail except where required to define behavior.
---
## **1\. Architectural Invariants (Global)**
These rules apply everywhere unless explicitly stated otherwise.
### **1.1 Control-Flow Law**
* **Only the runner boundary classifies failures**
* Helper and domain functions:
  * MUST NOT catch broad exceptions
  * MUST raise typed Sentinel errors or let exceptions propagate
* No function outside `run_job()` decides retry/skip/abort behavior
### **1.2 Boring Code Rule**
* Prefer explicit, predictable control flow
* No clever abstractions
* No hidden retries
* No implicit global state
### **1.3 Cost & Safety Awareness**
* Jobs MUST enforce guardrails (object caps, batch sizes, time bounds)
* Reprocessing MUST be idempotent
* Logging MUST support forensic reconstruction
---
## **2\. Logging Contract (`backend/lib/logging.py`)**
### **2.1 Logging Model**
* **Stdout only**
* Two formats:
  * Human (local/dev)
  * JSON (prod/containers)
### **2.2 Required Base Context**
Provided once at logger creation:
* `service`
* `env`
* `pipe`
Optional:
* `tenant`
* `run_id`
* `request_id`
### **2.3 Bound Context**
* Context is stored via `contextvars`
* Use:
  * `bind_context(k=v, ...)`
  * `clear_context()`
* Intended for per-environment, per-item, or per-request scoping
### **2.4 Event Fields**
`BoundLogger` allows:
 `log.info("message", key=value)`
*   
* Event fields:
  * Are merged with bound context
  * Must be JSON-serializable
  * Must NOT overwrite reserved fields
### **2.5 Reserved Fields**
`service, env, pipe, tenant, run_id, request_id`
### **2.6 Exceptions**
* `log.exception()` emits stack trace
* Used **only** for unexpected failures (Fatal)
---
## **3\. Error Taxonomy (`backend/lib/errors.py`)**
### **3.1 Error Categories**
Each error maps to a **safe action**:
| Class | Meaning | Action |
| ----- | ----- | ----- |
| `RetryableError` | Temporary failure | Retry (bounded) |
| `SkipItemError` | No work / safe skip | Exit SKIPPED |
| `AbortJobError` | Unsafe to continue | Exit ABORTED |
| `FatalError` | Bug / unknown | Exit FAILED |
### **3.2 Rules**
* Errors MUST be raised intentionally
* No catching \+ rethrowing just to “add context”
* Use `detail=` only for structured diagnostics
### **3.3 ErrorPolicy**
Centralized retry behavior:
* Bounded attempts
* Exponential backoff
* Bounded jitter
* Deterministic and testable
Only the runner uses `ErrorPolicy`.
---
## **4\. Runner Boundary (`backend/lib/runner.py`)**
### **4.1 Purpose**
`run_job()` is the **only execution boundary** for jobs.
It is responsible for:
* Logger setup
* Run ID creation
* Error classification
* Retry logic
* Stable exit codes
* Hero summary line
### **4.2 Runner Config Contract**
Runner config is a **dict only**.
Required keys:
`service, env, pipe`
Optional keys:
`tenant, json_logs`
Rules:
* Unknown keys → immediate error
* Missing required keys → immediate error
* No environment variables read here
### **4.3 Job Signature**
`def job(log: BoundLogger, ctx: RunContext) -> int`
* Return `0` for success
* Non-zero return is allowed but discouraged
* Preferred signaling is via typed errors
### **4.4 Exit Codes**
`0   OK`  
`2   FAILED`  
`10  SKIPPED`  
`20  ABORTED`
### **4.5 Retry Semantics**
* ONLY `RetryableError` is retried
* Retries are bounded
* All retry events are logged
* Exhaustion emits ERROR and exits FAILED
### **4.6 Hero Line**
Runner ALWAYS emits a final line:
* duration
* attempts
* retries
* exit\_code
* category
* ok flag
This line is relied upon for operations and forensics.
---
## **5\. Database Contract (`backend/lib/db.py`)**
### **5.1 Connection Rules**
* Use `mysql_connect(env, database)`
* `env` must exist in `DB_CONNECT`
* `database` must be explicit (schema name)
### **5.2 Lifetime Rules**
* One connection per job
* Connection passed downward
* No hidden global connections
* Autocommit disabled
### **5.3 RDS-Proxy Safety**
* No session assumptions
* No temp tables
* No connection pinning
* Queries must be idempotent where possible
---
## **6\. Configuration Contract (`backend/lib/var.py`)**
### **6.1 Single Source of Truth**
`var.py` is the **only** place config is resolved.
* Code MAY exist here
* It is a system variable manager, not just constants
### **6.2 Responsibilities**
* Defaults
* Environment variable overrides (allow-listed)
* Future Secrets Manager integration
* Logging of override **events**, not values
### **6.3 Usage Rule**
* All other code IMPORTS from `var.py`
* No other module reads env vars or secrets
---
## **7\. Canonical Tables (Excerpt)**
### **7.1 `t_env.ingest_hours`**
* PK: `(environment_id, hour_utc)`
* Status enum: `started | complete | partial | error`
* Tracks ingest state, counts, timestamps
* Used for gap detection \+ self-healing
### **7.2 `t_env.waf_raw`**
* Immutable event storage
* `event_hash` UNIQUE for idempotency
* Indexed for forensic queries
* JSON preserved verbatim
---
## **8\. Job Pattern (Required Shape)**
* Thin entrypoint
* ALL\_CAPS config
* Single DB connection
* Context binding per environment/item
* No CLI args for jobs
* Runner owns lifecycle
---
## **9\. Tests as Contract**
Tests asserting runner behavior are **normative**, not incidental.
If tests and prose disagree, tests win.
---
## **10\. What This System Optimizes For**
* Predictability
* Forensic clarity
* Cost control
* Human trust
* Long-term maintainability
