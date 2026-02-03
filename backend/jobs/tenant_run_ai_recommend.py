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

import json
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Optional, Tuple

from backend.lib.db import mysql_connect
from backend.lib.runner import EXIT_OK, EXIT_FAILED

from backend.jobs.tenant_run_get_candidates import (
    generate_candidates_submission,
    write_submission_json,
)
from backend.jobs.tenant_run_get_recommendations import get_ai_recommendations

# =========================
# Static Variables
# =========================

OUTPUT_DIR = "backend/jobs/scratch"
OUTPUT_FILENAME = "candidates_ai.json"

SQL_UPSERT_WAF_RECS = """
INSERT INTO waf_recommendations
  (target_type, target_value, reason, severity, confidence, evidence_json,
   first_seen, last_seen, client_ip, user_agent_hash)
VALUES
  (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
ON DUPLICATE KEY UPDATE
  reason = VALUES(reason),
  severity = VALUES(severity),
  confidence = VALUES(confidence),
  evidence_json = VALUES(evidence_json),
  first_seen = VALUES(first_seen),
  last_seen = VALUES(last_seen),
  client_ip = VALUES(client_ip),
  user_agent_hash = VALUES(user_agent_hash),
  last_error = NULL
""".strip()

# =======================
# Helper Functions
# =======================

def _parse_rfc3339_to_mysql_dt_utc_naive(s: Optional[str]) -> Optional[datetime]:
    """
    Input examples: "2026-01-21T14:00:00Z" or None
    Output: naive datetime in UTC (MySQL DATETIME stores no tz)
    """
    if not s:
        return None
    # "Z" -> "+00:00" for fromisoformat
    dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        # Assume already UTC if no tz (shouldn't happen if model follows contract)
        return dt
    dt_utc = dt.astimezone(timezone.utc)
    return dt_utc.replace(tzinfo=None)


def _ua_hash_hex_to_bytes(s: Optional[str]) -> Optional[bytes]:
    if not s:
        return None
    # 64 hex chars -> 32 bytes for BINARY(32)
    return bytes.fromhex(s)


def _build_rec_rows(recommendations: Iterable[Dict[str, Any]]) -> List[Tuple[Any, ...]]:
    rows: List[Tuple[Any, ...]] = []
    for r in recommendations:
        evidence = r.get("evidence_json")
        # safest cross-driver: store JSON as string (MySQL JSON accepts this)
        evidence_payload = None if evidence is None else json.dumps(evidence, separators=(",", ":"), ensure_ascii=False)

        rows.append(
            (
                r["target_type"],
                r["target_value"],
                r["reason"],
                int(r["severity"]),
                int(r["confidence"]),
                evidence_payload,
                _parse_rfc3339_to_mysql_dt_utc_naive(r.get("first_seen")),
                _parse_rfc3339_to_mysql_dt_utc_naive(r.get("last_seen")),
                r.get("client_ip"),
                _ua_hash_hex_to_bytes(r.get("user_agent_hash")),
            )
        )
    return rows

def _parse_rfc3339_to_mysql_dt_utc_naive(s: Optional[str]) -> Optional[datetime]:
    """
    Input examples: "2026-01-21T14:00:00Z" or None
    Output: naive datetime in UTC (MySQL DATETIME stores no tz)
    """
    if not s:
        return None
    # "Z" -> "+00:00" for fromisoformat
    dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        # Assume already UTC if no tz (shouldn't happen if model follows contract)
        return dt
    dt_utc = dt.astimezone(timezone.utc)
    return dt_utc.replace(tzinfo=None)


def _ua_hash_hex_to_bytes(s: Optional[str]) -> Optional[bytes]:
    if not s:
        return None
    # 64 hex chars -> 32 bytes for BINARY(32)
    return bytes.fromhex(s)


def _build_rec_rows(recommendations: Iterable[Dict[str, Any]]) -> List[Tuple[Any, ...]]:
    rows: List[Tuple[Any, ...]] = []
    for r in recommendations:
        evidence = r.get("evidence_json")
        # safest cross-driver: store JSON as string (MySQL JSON accepts this)
        evidence_payload = None if evidence is None else json.dumps(evidence, separators=(",", ":"), ensure_ascii=False)

        rows.append(
            (
                r["target_type"],
                r["target_value"],
                r["reason"],
                int(r["severity"]),
                int(r["confidence"]),
                evidence_payload,
                _parse_rfc3339_to_mysql_dt_utc_naive(r.get("first_seen")),
                _parse_rfc3339_to_mysql_dt_utc_naive(r.get("last_seen")),
                r.get("client_ip"),
                _ua_hash_hex_to_bytes(r.get("user_agent_hash")),
            )
        )
    return rows

SQL_UPSERT_WAF_RECS = """
INSERT INTO waf_recommendations
  (target_type, target_value, reason, severity, confidence, evidence_json,
   first_seen, last_seen, client_ip, user_agent_hash)
VALUES
  (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
ON DUPLICATE KEY UPDATE
  reason = VALUES(reason),
  severity = VALUES(severity),
  confidence = VALUES(confidence),
  evidence_json = VALUES(evidence_json),
  first_seen = VALUES(first_seen),
  last_seen = VALUES(last_seen),
  client_ip = VALUES(client_ip),
  user_agent_hash = VALUES(user_agent_hash),
  last_error = NULL
""".strip()


def _parse_rfc3339_to_mysql_dt_utc_naive(s: Optional[str]) -> Optional[datetime]:
    """
    Input examples: "2026-01-21T14:00:00Z" or None
    Output: naive datetime in UTC (MySQL DATETIME stores no tz)
    """
    if not s:
        return None
    # "Z" -> "+00:00" for fromisoformat
    dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        # Assume already UTC if no tz (shouldn't happen if model follows contract)
        return dt
    dt_utc = dt.astimezone(timezone.utc)
    return dt_utc.replace(tzinfo=None)


def _ua_hash_hex_to_bytes(s: Optional[str]) -> Optional[bytes]:
    if not s:
        return None
    # 64 hex chars -> 32 bytes for BINARY(32)
    return bytes.fromhex(s)


def _build_rec_rows(recommendations: Iterable[Dict[str, Any]]) -> List[Tuple[Any, ...]]:
    rows: List[Tuple[Any, ...]] = []
    for r in recommendations:
        evidence = r.get("evidence_json")
        evidence_payload = None if evidence is None else json.dumps(evidence, separators=(",", ":"), ensure_ascii=False)

        rows.append(
            (
                r["target_type"],
                r["target_value"],
                r["reason"],
                int(r["severity"]),
                int(r["confidence"]),
                evidence_payload,
                _parse_rfc3339_to_mysql_dt_utc_naive(r.get("first_seen")),
                _parse_rfc3339_to_mysql_dt_utc_naive(r.get("last_seen")),
                r.get("client_ip"),
                _ua_hash_hex_to_bytes(r.get("user_agent_hash")),
            )
        )
    return rows


def persist_waf_recommendations(
    log,
    *,
    connect_key: str,
    schema: str,
    obj: Dict[str, Any],
) -> int:
    recs = obj.get("recommendations") or []
    if not recs:
        log.info("waf.recs.persist.skip_empty", schema=schema, connect_key=connect_key)
        return EXIT_OK

    rows = _build_rec_rows(recs)

    conn = mysql_connect(connect_key, schema)
    cur = conn.cursor()
    cur.executemany(SQL_UPSERT_WAF_RECS, rows)
    conn.commit()

    log.info(
        "waf.recs.persist.ok",
        schema=schema,
        connect_key=connect_key,
        recommendations=int(len(recs)),
        rowcount=int(getattr(cur, "rowcount", -1)),
    )
    return EXIT_OK


# ========================
# Main Functions
# ========================

def generate_ai_candidates(log, ctx, environment) -> int:
    """
    Generate the bounded candidates JSON artifact.

    NOTE:
    - Candidate discovery comes from ClickHouse rollups (inside generate_candidates_submission).
    - Ledger reconciliation uses MySQL waf_recommendations (inside generate_candidates_submission).
    - This function opens ONE MySQL connection using backend.lib.db.mysql_connect and passes it down.
    """
    inputs = get_tenant_run_inputs()
    connect_key = environment["mysql_connect_key"]
    schema = environment["mysql_schema"]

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
    return submission


def run_ai_recommend(log, ctx, environment) -> int:
    """
    Master AI orchestrator invoked per environment from tenant_run.py.

    Milestone 1: candidates-only.
    Later: model call + MySQL ledger writes.
    """
    inputs = get_tenant_run_inputs()
    log.info("ai.recommend.begin", env_id=environment.get("id"), env_slug=environment.get("slug"))

    submission = generate_ai_candidates(log, ctx, environment)
    recs = get_ai_recommendations(log=log, ctx=ctx, environment=environment, submission=submission)
    obj = get_ai_recommendations(log=log, ctx=ctx, environment=environment, submission=submission)

    # IMPORTANT: use the same DB/schema you already use for the ledger.
    # If you already have it in ctx / environment, pass that exact value here.
    persist_waf_recommendations(
        log,
        connect_key=environment['mysql_connect_key'],
        schema=inputs['schema'], 
        obj=obj,
    )

    log.info("ai.recommend.complete", env_id=environment.get("id"), env_slug=environment.get("slug"), recommendation_count=len(recs.get("recommendations", [])))
    
    return EXIT_OK
