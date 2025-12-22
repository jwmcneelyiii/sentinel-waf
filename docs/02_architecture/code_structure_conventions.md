## **Executable Scripts, Runner Boundary, and Error Discipline**
### **Purpose**
All SentinelWAF executable Python scripts follow a **single, explicit execution model** designed for:
* operational clarity
* predictable failure behavior
* bounded retries
* forensic-quality logging
* easy handoff to future maintainers or acquirers
This model is **mandatory**, not stylistic.
---
### **1\. Executable Script Contract (Mandatory)**
Every executable Python script **must** follow this structure.
#### **Static configuration block (required)**
* Must appear at the top of the file
* Constants only
* No dynamic computation
* No environment-variable lookups
Example:
`from backend.lib.var import RUNNER_DEFAULTS as RUNNER`
`RUNNER["pipe"] = "ingest"`  
`RUNNER["tenant"] = "example"`
#### **Exactly one job function (required)**
`def job(log: BoundLogger, ctx: RunContext) -> int:`  
    `...`
Rules:
* All meaningful executable work happens **inside this function**
* No side effects at import time
* The function represents **one unit of supervised work**
#### **Exactly one call to `run_job()` (required)**
Must occur under:
`if __name__ == "__main__":`  
    `raise SystemExit(run_job(...))`
Rules:
* No other execution paths
* `main()` is optional ceremony, not required
Rule of thumb:  
 If code runs before `run_job()` is called, it is almost certainly wrong.
---
### **2\. Functions as Supervision Boundaries**
In SentinelWAF, **functions are not just helpers** — they are **structural boundaries**.
Facts:
* The runner supervises **one function**
* The function is restarted **from the top** on retry
* There is no partial resume and no line-level recovery
Implication:
* Any state that must survive retries **must live outside the function call**
  * database
  * filesystem
  * external service
  * test-only in-memory objects (explicitly)
This makes retries honest, visible, and reproducible.
---
### **3\. Runner Configuration (Dict-Only, Mandatory)**
The runner configuration uses a **dict-only API**.
#### **Source of truth**
`lib/var.py` defines:
`RUNNER_DEFAULTS = {`  
    `"service": "sentinelwaf",`  
    `"env": "dev",`  
    `"pipe": "local",`  
    `"tenant": None,`  
    `"json_logs": False,`  
`}`
#### **Script usage**
Each script must use one of the following patterns.
Explicit copy:
`from backend.lib.var import RUNNER_DEFAULTS`
`RUNNER = dict(RUNNER_DEFAULTS)`  
`RUNNER["pipe"] = "smoketest"`
Preferred shorthand:
`from backend.lib.var import RUNNER_DEFAULTS as RUNNER`
`RUNNER["pipe"] = "smoketest"`
Rules:
* Overrides happen **only in the static config block**
* No mutation of runner config after execution begins
* No merging
* No precedence rules
* No hidden defaults
* Unknown keys are a **hard error**
* Missing required keys are a **hard error**
Required keys:
* `service`
* `env`
* `pipe`
Optional keys:
* `tenant`
* `json_logs`
---
### **4\. Error Taxonomy and Control Flow (Mandatory)**
Jobs communicate outcomes to the runner **only** via:
* return values
* specific domain exceptions
Allowed control-flow exceptions:
| Exception | Meaning | Runner behavior |
| ----- | ----- | ----- |
| `RetryableError` | Transient failure | Retry (bounded, with backoff) |
| `SkipItemError` | Nothing to do / safe skip | Exit cleanly with skip code |
| `AbortJobError` | Known unrecoverable state | Abort immediately |
| Any other exception | Bug / unexpected failure | Fatal, with stack trace |
Rules:
* The runner **never** catches `BaseException`
* Retries restart the **entire job function**
* Retry behavior is governed centrally by `ErrorPolicy`
* Jobs **must not** implement their own retry loops
---
### **5\. Exit Codes and Semantics**
Exit codes are stable and boring by design.
| Code | Meaning |
| ----- | ----- |
| 0 | Success |
| 10 | Skipped (safe) |
| 20 | Aborted |
| 2 | Failed |
Rules:
* If a job returns a **non-zero** value:
  * the runner exits immediately
  * the outcome category is `NonZeroExit`
---
### **6\. Logging Guarantees**
Each run has:
* exactly **one `run_id`**
* structured logs correlated by that `run_id`
* a guaranteed **hero summary line** at completion
The runner is responsible for:
* start log
* retry logs
* termination logs
* final summary
Jobs should log **what they are doing**, not **how they are supervised**.
---
### **7\. Philosophy (Why This Exists)**
This structure is intentional.
* Low ceremony, high consistency
* Explicit control flow over “Python magic”
* Failure modes that are legible at 3 AM
* Code that explains itself to future humans
If something feels clever, it is probably wrong.
---
### **What *not* to add (Important)**
* No decorators for retries
* No implicit global state
* No environment-variable driven behavior
* No import-time execution
* No framework-level magic
