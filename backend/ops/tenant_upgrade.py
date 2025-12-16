#!/usr/bin/env python3
"""
Run tenant Alembic upgrades across all active tenants listed in the global DB.

Assumptions:
- backend/lib/var.py defines DB_CONNECT with profiles: dev/stg/prd
- global tenants table: <GLOBAL_DB>.tenants (schema_name, is_active)
- alembic tenant stack config: alembic_tenant.ini
"""

from __future__ import annotations

import subprocess
import sys
from typing import List

import pymysql
import os
import subprocess

from lib.var import DB_CONNECT


# =========================
# CONFIG (edit here)
# =========================
PROFILE = "dev"          # dev | stg | prd
GLOBAL_DB = "g_sw"       # global schema name
ALEMBIC_INI = f"alembic/tenant/{PROFILE}.ini"

# Optional: if you want to filter to certain tenants only
ONLY_TENANTS: List[str] | None = None   # e.g. ["t_env", "t_tn"]
# =========================


def fetch_active_tenant_dbs() -> List[str]:
    c = DB_CONNECT[PROFILE]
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
        dbs = [d for d in dbs if d in ONLY_TENANTS]

    return dbs


def run_alembic_upgrade(dbname: str) -> None:
    cmd = [
        "alembic",
        "-c",
        ALEMBIC_INI,
        "-x",
        f"profile={PROFILE}",
        "-x",
        f"dbname={dbname}",
        "upgrade",
        "head",
    ]

    print(f"==> upgrading tenant db: {dbname} (profile={PROFILE})")
    result = subprocess.run(cmd, text=True)

    if result.returncode != 0:
        raise RuntimeError(f"Alembic failed for db '{dbname}' (exit {result.returncode})")


def main() -> int:
    dbs = fetch_active_tenant_dbs()
    if not dbs:
        print(f"No active tenants found in {GLOBAL_DB}.tenants (profile={PROFILE}).")
        return 0

    print(f"Active tenants: {', '.join(dbs)}")
    for db in dbs:
        run_alembic_upgrade(db)

    print("All tenant upgrades complete.")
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
