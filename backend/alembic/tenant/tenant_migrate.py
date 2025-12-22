#!/usr/bin/env python3
"""
Run tenant Alembic migrations (upgrade/downgrade) across all active tenants.

Intended to be run from the project root:
python -m backend.alembic.tenant.tenant_migrate --pipe dev

Named CLI args only:
  --pipe   dev | stg | prd
  --mode   upgrade | downgrade
  --target head | -1 | base | <revision>

Safety:
  - REALLY_RUN is a top-level variable only.
  - If REALLY_RUN is False, commands are printed but NOT executed.
"""

from __future__ import annotations

import argparse
import subprocess
from typing import List, Optional

import pymysql

from backend.lib.var import DB_CONNECT


# =========================
# CONFIG (defaults)
# =========================
DEFAULT_PIPE = "dev"
DEFAULT_MODE = "upgrade"
DEFAULT_TARGET = "head"

GLOBAL_DB = "g_sw"
ALEMBIC_INI = "backend/alembic/tenant/alembic.ini"

ONLY_TENANTS: Optional[List[str]] = None

# SAFETY SWITCH (NO CLI OVERRIDE)
REALLY_RUN = True
# =========================


def fetch_active_tenant_dbs(pipe: str) -> List[str]:
    c = DB_CONNECT[pipe]
    conn = pymysql.connect(
        host=c["host"],
        port=int(c["port"]),
        user=c["user"],
        password=c["password"],
        database=GLOBAL_DB,
        charset="utf8mb4",
        cursorclass=pymysql.cursors.Cursor,
        autocommit=True,
    )

    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT schema_name
                FROM tenants
                WHERE is_active = 1
                ORDER BY id
                """
            )
            rows = cur.fetchall()
    finally:
        conn.close()

    dbs = [r[0] for r in rows]
    if ONLY_TENANTS is not None:
        wanted = set(ONLY_TENANTS)
        dbs = [d for d in dbs if d in wanted]
    return dbs


def build_alembic_cmd(dbname: str, pipe: str, mode: str, target: str) -> List[str]:
    return [
        "alembic",
        "-c",
        ALEMBIC_INI,
        "-x",
        f"pipe={pipe}",
        "-x",
        f"dbname={dbname}",
        mode,
        target,
    ]


def run_for_tenant(dbname: str, pipe: str, mode: str, target: str) -> None:
    cmd = build_alembic_cmd(dbname, pipe, mode, target)
    print(f"==> {mode} tenant db: {dbname} (pipe={pipe}, target={target})")
    print("    " + " ".join(cmd))

    if not REALLY_RUN:
        print("    [dry-run] REALLY_RUN is False; not executing.\n")
        return

    result = subprocess.run(cmd, text=True)
    if result.returncode != 0:
        raise RuntimeError(f"Alembic failed for db '{dbname}' (exit {result.returncode})")

    print("    [ok]\n")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="python -m ops.tenant_migrate",
        description="Run Alembic tenant migrations across all active tenant schemas.",
    )

    parser.add_argument(
        "--pipe",
        default=DEFAULT_PIPE,
        choices=["dev", "stg", "prd"],
        help=f"Pipeline/profile to use (default: {DEFAULT_PIPE})",
    )

    parser.add_argument(
        "--mode",
        default=DEFAULT_MODE,
        choices=["upgrade", "downgrade"],
        help=f"Migration direction (default: {DEFAULT_MODE})",
    )

    parser.add_argument(
        "--target",
        default=DEFAULT_TARGET,
        help=f"Alembic target (default: {DEFAULT_TARGET})",
    )

    return parser.parse_args()


def main() -> int:
    args = parse_args()

    pipe = args.pipe
    mode = args.mode
    target = args.target

    dbs = fetch_active_tenant_dbs(pipe)
    if not dbs:
        print(f"No active tenants found in {GLOBAL_DB}.tenants (pipe={pipe}).")
        return 0

    print(f"Active tenants: {', '.join(dbs)}")
    print(f"Pipe: {pipe} | Mode: {mode} | Target: {target} | REALLY_RUN: {REALLY_RUN}")
    if ONLY_TENANTS:
        print(f"ONLY_TENANTS filter: {ONLY_TENANTS}")
    print("")

    for db in dbs:
        run_for_tenant(db, pipe, mode, target)

    print("All tenant migrations complete.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        print("\nInterrupted.")
        raise SystemExit(130)
    except Exception as e:
        print(f"\nERROR: {e}")
        raise SystemExit(1)
