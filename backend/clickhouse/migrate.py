"""
ClickHouse tenant migrations (upgrade-only, Alembic-like single-head).

- Reads SQL files in migrations/tenants named like:
    00000_create_schema_version.sql
    00001_create_waf_raw.sql
    ...

- Ensures schema_version table exists by running 00000_* first if needed
- Applies missing migrations in order
- Stores "latest applied" version only (single-head)

No external deps: uses stdlib urllib against ClickHouse HTTP port (8123).
"""

from __future__ import annotations

import os
import re
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


# =========================
# CONFIG (edit these)
# =========================

CH_HOST = "dev-sw.ch.internal"
CH_HTTP_PORT = 8123
CH_USER = "default"
CH_PASSWORD = ""  # empty is fine for local
CH_DATABASE = "t_env"  # tenant DB to migrate

# Where migrations live, relative to THIS file
MIGRATIONS_DIR = Path(__file__).resolve().parent / "migrations" / "tenants"

# Registry table/columns (must match 00000_create_schema_version.sql)
SCHEMA_VERSION_TABLE = "schema_version"
SCHEMA_VERSION_COL = "version"

# Optional: safety, require filename prefix to be 5 digits
MIGRATION_RE = re.compile(r"^(?P<ver>\d{5})_.*\.sql$")

# =========================


class AbortJobError(RuntimeError):
    pass


@dataclass(frozen=True)
class Migration:
    version: int
    path: Path


def _ch_http_query(sql: str, database: str) -> str:
    """
    Execute a ClickHouse query via HTTP.
    Returns response text (for SELECT); empty for DDL/DML usually.
    Raises on HTTP errors.
    """
    params = {
        "database": database,
        "user": CH_USER,
    }
    if CH_PASSWORD:
        params["password"] = CH_PASSWORD

    url = f"http://{CH_HOST}:{CH_HTTP_PORT}/?{urlencode(params)}"
    data = sql.encode("utf-8")

    req = Request(url=url, data=data, method="POST")
    try:
        with urlopen(req, timeout=30) as resp:
            return resp.read().decode("utf-8", errors="replace")
    except HTTPError as e:
        body = ""
        try:
            body = e.read().decode("utf-8", errors="replace")
        except Exception:
            body = ""
        raise AbortJobError(f"ClickHouse HTTPError {e.code}: {e.reason}\nSQL:\n{sql}\nBODY:\n{body}") from e
    except URLError as e:
        raise AbortJobError(f"ClickHouse connection error: {e}\nTried: {url}") from e


def _discover_migrations(dir_path: Path) -> List[Migration]:
    if not dir_path.exists():
        raise AbortJobError(f"Migrations dir not found: {dir_path}")

    migrations: List[Migration] = []
    for p in sorted(dir_path.iterdir()):
        if not p.is_file():
            continue
        m = MIGRATION_RE.match(p.name)
        if not m:
            continue
        ver = int(m.group("ver"))
        migrations.append(Migration(version=ver, path=p))

    if not migrations:
        raise AbortJobError(f"No migrations found in {dir_path} matching {MIGRATION_RE.pattern}")

    migrations.sort(key=lambda x: x.version)
    return migrations


def _schema_version_table_exists() -> bool:
    sql = (
        "SELECT count() "
        "FROM system.tables "
        f"WHERE database = '{CH_DATABASE}' "
        f"AND name = '{SCHEMA_VERSION_TABLE}'"
    )
    out = _ch_http_query(sql, database="default").strip()
    # out should be "0" or "1"
    return out == "1"


def _get_current_version() -> int:
    # If table doesn't exist, version is 0 and we will apply 00000 first.
    if not _schema_version_table_exists():
        return -1

    # Single-head model: we store one row only. If multiple rows exist,
    # take max() as a safe fallback.
    sql = f"SELECT max({SCHEMA_VERSION_COL}) FROM {SCHEMA_VERSION_TABLE}"
    out = _ch_http_query(sql, database=CH_DATABASE).strip()
    if out == "" or out.upper() == "NULL":
        return -1
    return int(out)


def _apply_sql_file(path: Path) -> None:
    sql = path.read_text(encoding="utf-8")
    # Allow multi-statement files by splitting on semicolon, but do it safely:
    # ClickHouse accepts multi-statements only with allow_multiquery; easiest is
    # to send statements one by one.
    statements = [s.strip() for s in sql.split(";") if s.strip()]
    for stmt in statements:
        _ch_http_query(stmt, database=CH_DATABASE)


def _record_version(version: int) -> None:
    # Single-head: replace contents with one row.
    # Assumes schema_version table supports INSERT and can be truncated.
    _ch_http_query(f"TRUNCATE TABLE {SCHEMA_VERSION_TABLE}", database=CH_DATABASE)

    applied_at = int(time.time())
    # We try to insert with applied_at if column exists; if not, fall back to version only.
    # (We do NOT do broad exception catching in helpers—so we probe deterministically.)
    # Probe columns:
    cols_sql = (
        "SELECT name "
        "FROM system.columns "
        f"WHERE database = '{CH_DATABASE}' AND table = '{SCHEMA_VERSION_TABLE}'"
    )
    cols_out = _ch_http_query(cols_sql, database="default")
    cols = {line.strip() for line in cols_out.splitlines() if line.strip()}

    if "applied_at_utc" in cols:
        ins = (
            f"INSERT INTO {SCHEMA_VERSION_TABLE} ({SCHEMA_VERSION_COL}, applied_at_utc) "
            f"VALUES ({version}, toDateTime({applied_at}))"
        )
    elif "applied_at" in cols:
        ins = (
            f"INSERT INTO {SCHEMA_VERSION_TABLE} ({SCHEMA_VERSION_COL}, applied_at) "
            f"VALUES ({version}, toDateTime({applied_at}))"
        )
    else:
        ins = f"INSERT INTO {SCHEMA_VERSION_TABLE} ({SCHEMA_VERSION_COL}) VALUES ({version})"

    _ch_http_query(ins, database=CH_DATABASE)


def _ensure_database_exists() -> None:
    _ch_http_query(f"CREATE DATABASE IF NOT EXISTS {CH_DATABASE}", database="default")


def main() -> int:
    _ensure_database_exists()

    migrations = _discover_migrations(MIGRATIONS_DIR)

    current = _get_current_version()

    # We expect 00000_* to create schema_version table.
    # If it doesn't exist, force-apply the first migration(s) up to 00000.
    if current < 0:
        first = migrations[0]
        if first.version != 0:
            raise AbortJobError(
                f"schema_version table missing, but first migration is not 00000_*. "
                f"Found first version={first.version} at {first.path.name}"
            )
        print(f"[CH MIGRATE] Applying bootstrap: {first.path.name}")
        _apply_sql_file(first.path)

        # After bootstrap, record 0 (if your 00000 already inserts, this will overwrite to 0)
        _record_version(0)
        current = 0

    pending = [m for m in migrations if m.version > current]

    if not pending:
        print(f"[CH MIGRATE] OK: {CH_DATABASE} already at version {current:05d}")
        return 0

    print(f"[CH MIGRATE] {CH_DATABASE}: current {current:05d}, applying {len(pending)} migration(s)")

    for m in pending:
        print(f"[CH MIGRATE] Applying {m.version:05d}: {m.path.name}")
        _apply_sql_file(m.path)
        _record_version(m.version)

    print(f"[CH MIGRATE] DONE: {CH_DATABASE} now at version {pending[-1].version:05d}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except AbortJobError as e:
        print(f"[CH MIGRATE] FATAL: {e}", file=sys.stderr)
        raise SystemExit(2)