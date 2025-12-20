# SentinelWAF Engineering Conventions

> **Status:** Active  
> **Scope:** SentinelWAF backend engineering  
> **Applies to:** All Python code in this repository  
> **Last updated:** 2025-12-19

## Purpose
This document defines engineering conventions for SentinelWAF so the backend remains cohesive, readable, testable, and production-safe—without over-engineering.

It is intentionally opinionated. These conventions exist to reduce entropy, prevent avoidable mistakes, and keep the codebase pleasant to work in over time.

Applies to:
- backend libraries (`backend/lib`, `backend/ingest`, etc.)
- operational scripts (`onboarding/`, `crons/`, `tools/`)
- future API service code (REST-ish backend + SPA frontend)

---

## 1. Core Principles

### 1.1 Organize around safe actions
When failures occur, code must take the **safest next action**:
- retry transient failures
- skip bad items when safe
- abort a job when continuing is unsafe
- crash only for true “fatal / bug / invariant broken” conditions

### 1.2 Boundary decides, deep code reports
- **Deep code** (libraries, classes): does work, raises meaningful exceptions, logs local events.
- **Boundary code** (`main()` in scripts, API entrypoints): configures logging, sets context, catches top-level exceptions, decides retry/abort/exit.

### 1.3 Idempotency by default
All ingest and maintenance tasks must be safe to re-run:
- unique keys + upserts / replace semantics
- reprocessing windows are normal, not exceptional

### 1.4 Relational DB means relational data
If data is stored in MySQL:
- store discrete, queryable columns
- avoid serialized blobs of application objects
- JSON columns only with a clear query and indexing strategy

---

## 2. Repository Structure

### 2.1 Keep entrypoints thin
Scripts remain procedural and readable; they orchestrate internal components.

Pattern:
- **scripts**: `onboarding/`, `crons/`, `tools/`
- **reusable implementation**: `backend/ingest/...`, `backend/lib/...`

Example layout:

~~~
backend/
  lib/
    db.py
    log.py
    settings.py
  ingest/
    waf_raw/
      identity.py
      source_s3.py
      parse_waf.py
      sink_mysql.py
      job.py
onboarding/
  smoketest/
    ingest_s3_to_waf_raw.py
~~~

### 2.2 “Tangible objects” only
Classes must correspond to real system nouns.

Canonical WAF ingest objects:
- `IntegrationIdentity` — AssumeRole/session handling
- `WafLogSource` — S3 listing/fetch strategy
- `WafLogParser` — parse/normalize + drop reasons
- `WafRawSink` — MySQL upsert + idempotency
- `IngestJob` — orchestration and policy application

Avoid:
- deep inheritance hierarchies
- factory/manager sprawl

---

## 3. File Headers and Executable Scripts

### 3.1 File header docstring
Every file begins with a docstring describing:
- what it is
- what it does
- key constraints or invariants
- (scripts) how and where it runs

### 3.2 `main()` required for executable scripts
For **scripts you run** (cron jobs, onboarding tools, one-offs):
- define `main() -> int`
- terminate with:

~~~python
if __name__ == "__main__":
    raise SystemExit(main())
~~~

For **library modules** (class definitions, helpers, `var.py`):
- no `main()` required

### 3.3 Script configuration conventions
- No CLI arguments by default.
- Configuration variables live at the top in **ALL_CAPS_SNAKE_CASE**.
- Secrets are not embedded in code.

---

## 4. Naming Conventions
- Files: `snake_case.py`
- Classes: `PascalCase` nouns (`WafLogParser`)
- Functions/methods: `snake_case` verbs (`list_objects`, `parse_stream`)
- Constants: `ALL_CAPS_SNAKE_CASE`

---

## 5. Logging Conventions

### 5.1 Output and format
- Logs go to **stdout**.
- Local development: **human-readable** format.
- Staging/production: **JSON logs** (JSONL, one object per line).

### 5.2 No printing in library code
- No `print()` in deep code.
- Scripts should also prefer logging; `print()` only for rare UX cases.

### 5.3 Required context fields
Every log record should include (when applicable):
- `service` (e.g. `sentinelwaf-ingest`)
- `env` (`dev`, `stg`, `prd`)
- `pipe`
- `tenant`
- `run_id` (jobs) or `request_id` (API)

Context should be injected automatically (e.g., via contextvars or logger adapters).

### 5.4 Logging quality rules (anti-noise)
Logs must be **readable, bounded, and useful**.

**Message quality**
- `msg` is a clear human sentence fragment (“ingest completed”).
- Avoid dumping large dicts, payloads, or raw records.

**Granularity by level**
- `INFO`: high-level events and milestones.
- `DEBUG`: per-object or per-batch detail (high volume allowed here).
- `WARNING`: recoverable anomalies.
- `ERROR`: failed step with recovery attempt.
- `CRITICAL`: cannot proceed safely.

**Payload discipline**
- Never log secrets, credentials, tokens.
- Avoid full query strings or headers.
- Prefer counts, hashes, and redacted snippets.

### 5.5 One “hero line” per run
Every job emits one final summary log at `INFO` with stable fields:
- `status`: `ok | partial | failed`
- key counts
- duration

This line should be pleasant to read locally and fully queryable in production.

---

## 6. Failure Handling and Exceptions

### 6.1 Safe-action categories
A. **Retryable (transient)** — retry with bounded backoff + jitter  
B. **Skippable (item-level)** — drop item, record reason, continue  
C. **Abortable (job-level)** — stop job safely, exit non-zero  
D. **Fatal** — unexpected / unsafe; crash

### 6.2 Exception taxonomy
Deep code may raise:
- `RetryableError` → A
- `SkipItemError` → B
- `AbortJobError` → C

Anything else is treated as **Fatal (D)** at the boundary.

### 6.3 Catching rules
- Deep code catches only when it can recover locally.
- Boundary code has one “last-chance” handler:
  - logs stack trace
  - decides exit code
  - emits final summary when possible

### 6.4 Never catch `BaseException`
Do not catch `KeyboardInterrupt` or `SystemExit`.

### 6.5 ErrorPolicy
A single global policy governs:
- retry limits
- backoff + jitter behavior
- whether partial success is allowed

---

## 7. Exit Codes
Standard job exit codes:
- `0` — OK
- `2` — PARTIAL
- `3` — FAILED (abortable)
- `10` — FATAL

Scripts return an int from `main()` and exit via `SystemExit`.

---

## 8. Database Schema Changes (DDL)

### 8.1 Alembic is the source of truth
All schema changes must be performed via **Alembic migrations** committed to the repository.

### 8.2 No runtime DDL
Application code must not execute ad-hoc DDL at runtime.

### 8.3 Tenant provisioning exception
Tenant schema creation may be automated, but must do so by invoking Alembic migrations—not handwritten DDL embedded in code.

---

## 9. Configuration and Secrets

### 9.1 Configuration sources
- MVD: `var.py` (outside repo/webroot) for DB connectivity.
- Global non-secret config:
  - environment variables
  - global schema tables
- Tenant config:
  - stored relationally (role ARNs, prefixes, schema/slug)

### 9.2 Secrets
- No secrets in code or repo.
- Future support for Secrets Manager / Parameter Store via abstraction.

---

## 10. Data Modeling Rules
- No serialized application objects in MySQL.
- JSON columns only with documented query/index strategy.
- Store UTC only; frontend renders locale.

---

## 11. Testing Conventions

### 11.1 “Confidence per minute”
Tests should make development easier, not harder.

### 11.2 Three-tier strategy
1. **Pure unit tests** — hashing, windows, parsing samples  
2. **Black-box class tests** — input → expected output/stats  
3. **Optional integration smoketest** — gated, end-to-end

### 11.3 Minimal mocking
Avoid heavy AWS mocking early. Prefer pure tests + gated integration tests.

---

## 12. Type Hints (light-touch, encouraged)
- Use type hints on public interfaces and core dataclasses.
- Avoid over-annotation.
- If hints reduce clarity, omit them.

---

## 13. Dependency Discipline
- Prefer standard library first.
- Add dependencies intentionally (retries, structured logging).
- Avoid heavyweight frameworks that add complexity or lock-in.

---

## 14. Security and Redaction
- Never log secrets or credentials.
- Prefer least-privilege IAM and AssumeRole.
- Clear separation of `dev` / `stg` / `prd`.

---

## 15. Package Management (Python)
- **Poetry is mandatory.**
- No raw `pip install`.
- All dependencies must be declared in `pyproject.toml`.
- Versions must be reproducible and committed with the codebase.

---

## 16. Git Hygiene (minimal)
- `main` must be runnable and clean.
- Work on feature branches.
- No secrets committed.
- Detailed branching/versioning policy is intentionally out of scope.

---

## Open Items
- Global schema tables for platform + tenant config
- Default retry/backoff parameters
- Log field schema finalization
- WAF redaction rules
- Standard integration-test resources
