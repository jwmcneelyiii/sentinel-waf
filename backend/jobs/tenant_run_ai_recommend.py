"""
tenant_run_ai_recommend.py

AI pipeline orchestrator (called from tenant_run.py per environment).

Milestone 1:
- Generate a bounded JSON candidates submission document (for review).
- No AI call yet.
- Ledger-aware create|update|exclude decisions.

Rules:
- ctx is runner identity/logging envelope, not operational config.
- Use backend.lib.db.mysql_connect(connect_key, schema) for MySQL connections.
- Open/close exactly one MySQL connection per invocation of this orchestrator (for now).
"""

from __future__ import annotations

from datetime import datetime, timezone
import os

from backend.lib.var import get_tenant_run_inputs
from backend.lib.db import mysql_connect

from backend.jobs.tenant_run_get_candidates import (
    generate_candidates_submission,
    write_submission_json,
)

# Exit codes (keep consistent with runner.py)
EXIT_OK = 0
EXIT_FAILED = 2

# =========================
# Static Variables
# =========================

OUTPUT_DIR = "backend/jobs/scratch"
OUTPUT_FILENAME = "candidates_ai.json"


def generate_ai_candidates(log, ctx, environment) -> int:
    """
    Generate the bounded candidates JSON artifact (Milestone 1).

    NOTE:
    - Candidate discovery comes from ClickHouse rollups (inside generate_candidates_submission).
    - Ledger reconciliation uses MySQL waf_recommendations (inside generate_candidates_submission).
    - This function opens ONE MySQL connection using backend.lib.db.mysql_connect and passes it down.
    """
    inputs = get_tenant_run_inputs()
    connect_key = inputs["connect_key"]
    schema = inputs["schema"]

    env_id = environment.get("id")
    env_slug = environment.get("slug")

    conn = mysql_connect(connect_key=connect_key, schema=schema)
    try:
        submission = generate_candidates_submission(
            ctx=ctx,
            mysql_conn=conn,
            environment=environment,
        )
    finally:
        conn.close()

    # Write JSON artifact
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    run_id = ctx["run_id"]
    pipe = ctx["pipe"]
    tenant = ctx["tenant"]  # may be None; allowed

    tenant_s = tenant if tenant is not None else "no_tenant"
    env_slug_s = env_slug if env_slug is not None else "no_env"
    env_id_s = str(env_id) if env_id is not None else "no_env_id"

    filename = f"{OUTPUT_FILENAME}_{pipe}_{tenant_s}_{env_slug_s}_{env_id_s}_{run_id}_{ts}.json"
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    output_path = os.path.join(OUTPUT_DIR, filename)

    write_submission_json(submission=submission, output_path=output_path)

    counts = submission.get("candidates", {})
    log.info(
        "ai.candidates.generated",
        output_path=output_path,
        env_id=env_id,
        env_slug=env_slug,
        count_ip=len(counts.get("ip", [])),
        count_ua=len(counts.get("ua", [])),
        count_uri=len(counts.get("uri", [])),
        discovery_window=submission.get("windows", {}).get("discovery", {}),
        history_window=submission.get("windows", {}).get("history", {}),
    )
    return EXIT_OK


def run_ai_recommend(log, ctx, environment) -> int:
    """
    Master AI orchestrator invoked per environment from tenant_run.py.

    Milestone 1: candidates-only.
    Later: model call + MySQL ledger writes.
    """
    log.info("ai.recommend.begin", env_id=environment.get("id"), env_slug=environment.get("slug"))

    rc = generate_ai_candidates(log, ctx, environment)
    if rc != 0:
        log.error("ai.recommend.candidates_failed", exit_code=rc)
        return rc

    log.info("ai.recommend.complete", env_id=environment.get("id"), env_slug=environment.get("slug"))
    return EXIT_OK
