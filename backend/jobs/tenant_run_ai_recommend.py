"""
tenant_run_ai_recommend.py

Milestone 1 job:
- Generate a bounded JSON candidates submission document (for review).
- No AI call yet.
- Ledger-aware create|update|exclude decisions.

Conventions:
- Thin entrypoint, ALL_CAPS config, no CLI args. :contentReference[oaicite:5]{index=5}
- Runner owns logging + failure classification. :contentReference[oaicite:6]{index=6}
- One DB connection per job; helpers do not open/close connections. :contentReference[oaicite:7]{index=7}
"""

from __future__ import annotations

from datetime import datetime, timezone
import os

from backend.lib import var
from backend.lib.db import mysql_connect
from backend.lib.runner import run_job

from backend.jobs.tenant_run_get_candidates import (
    generate_candidates_submission,
    write_submission_json,
)


# =========================
# Static Variables
# =========================

# NOTE: Top N per type (bounded output)
TOP_N_PER_TYPE = 25

# Hourly job, but small AI discovery window to avoid duplicates
DISCOVERY_HOURS = 2

# Candidate-centric history window for p50/p95/min/max/peak_hour enrichment
HISTORY_HOURS = 168  # 7 days

# Ledger filtering (configure as your statuses solidify)
EXCLUDE_STATUSES = ("applied", "active")
REJECTED_STATUSES = ("rejected",)
REJECTED_COOLDOWN_DAYS = 7

# ClickHouse HTTP timeout for SELECTs
CH_HTTP_TIMEOUT_SECS = 60

# MySQL schema holding waf_recommendations (set to your tenant schema name)
# IMPORTANT: Do not guess schema names in shared code; keep explicit config. :contentReference[oaicite:8]{index=8}
MYSQL_DATABASE = "t_env"

# Output directory for review artifacts
# Output directory for review artifacts
OUTPUT_DIR = "backend/jobs/scratch"
OUTPUT_FILENAME = "candidates.json"



def job_generate_ai_candidates(log, ctx) -> int:
    """
    Job signature required by runner: job(log, ctx) -> int
    """
    # Open exactly one MySQL connection for this job. :contentReference[oaicite:9]{index=9}
    conn = mysql_connect(env=ctx.env, database=MYSQL_DATABASE)

    # Generate submission (no writes to ledger in milestone 1)
    submission = generate_candidates_submission(
        ctx=ctx,
        var_module=var,
        mysql_conn=conn,
        discovery_hours=DISCOVERY_HOURS,
        history_hours=HISTORY_HOURS,
        top_n=TOP_N_PER_TYPE,
        exclude_statuses=EXCLUDE_STATUSES,
        rejected_statuses=REJECTED_STATUSES,
        rejected_cooldown_days=REJECTED_COOLDOWN_DAYS,
        ch_http_timeout_secs=CH_HTTP_TIMEOUT_SECS,
    )

    # Close connection before writing local artifact (keep DB lifecycle simple)
    conn.close()

    # Write JSON artifact
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    run_id = getattr(ctx, "run_id", "no_run_id")
    pipe = getattr(ctx, "pipe", "no_pipe")
    tenant = getattr(ctx, "tenant", "no_tenant")
    filename = f"{OUTPUT_FILENAME}_{pipe}_{tenant}_{run_id}_{ts}.json"
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    output_path = os.path.join(OUTPUT_DIR, filename)


    write_submission_json(submission=submission, output_path=output_path)

    # Emit one “hero” summary line (structured event) and return OK. :contentReference[oaicite:10]{index=10}
    counts = submission.get("candidates", {})
    log.info(
        "ai candidates submission generated",
        output_path=output_path,
        count_ip=len(counts.get("ip", [])),
        count_ua=len(counts.get("ua", [])),
        count_uri=len(counts.get("uri", [])),
        discovery_window=submission.get("windows", {}).get("discovery", {}),
        history_window=submission.get("windows", {}).get("history", {}),
    )
    return 0


def main() -> int:
    # Thin entrypoint; no CLI args. :contentReference[oaicite:11]{index=11}
    RUNNER = {
        "service": "tenant_run_ai_recommend",
        # env/pipe/tenant should be set by the calling context (ECS task / tenant_run).
        # For local dev, you can temporarily fill them in here.
        # "env": "dev",
        # "pipe": "dev",
        # "tenant": "acme",
    }
    return run_job(runner=RUNNER, job_fn=job_generate_ai_candidates)


if __name__ == "__main__":
    raise SystemExit(main())
