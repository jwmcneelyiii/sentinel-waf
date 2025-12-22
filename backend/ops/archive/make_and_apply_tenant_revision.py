#!/usr/bin/env python3
"""
One-shot tenant DDL workflow (dev by default).

Behavior (exactly two modes):

APPLY = False  (DRY RUN)
  - DOES NOT call Alembic
  - DOES NOT write any files
  - DOES NOT modify any databases
  - Prints exactly what it *would* do:
      * tenants targeted
      * alembic commands that would be run
      * where the revision would be created
      * basic SQL sizes

APPLY = True   (LIVE RUN)
  - Creates ONE new Alembic tenant revision (refuses duplicates for same MESSAGE slug)
  - Injects UP_SQL / DOWN_SQL into upgrade()/downgrade()
  - Upgrades ALL active tenants listed in g_sw.tenants (is_active=1)

Run from backend/ (recommended):
  python3 -m ops.make_and_apply_tenant_revision

You *can* also run as a script from backend/:
  python3 ops/make_and_apply_tenant_revision.py
"""

from __future__ import annotations

import re
import subprocess
import time
from pathlib import Path
from typing import List, NoReturn, Optional

import pymysql


# -------------------------------------------------------------------
# Bootstrap so this works BOTH as:
#   python3 -m ops.make_and_apply_tenant_revision
# and:
#   python3 ops/make_and_apply_tenant_revision.py
# -------------------------------------------------------------------
import sys as _sys
from pathlib import Path as _Path

_BACKEND_DIR = _Path(__file__).resolve().parents[1]  # .../backend
if str(_BACKEND_DIR) not in _sys.path:
    _sys.path.insert(0, str(_BACKEND_DIR))


from backend.lib.var import DB_CONNECT  # noqa: E402
from ops.archive.ddl_spec import MESSAGE, UP_SQL, DOWN_SQL  # noqa: E402


# =========================
# SAFETY SWITCH (top var)
# =========================
APPLY = True  # False = DRY RUN (prints plan only). True = create revision + apply to all tenants.
# =========================


# =========================
# CONFIG (edit rarely)
# =========================
PROFILE = "dev"                 # dev | stg | prd
GLOBAL_DB = "g_sw"              # global schema name (not in DB_CONNECT by design)
ALEMBIC_INI = "alembic_tenant.ini"
VERSIONS_DIR = Path("migrations_tenant/versions")
# =========================


def die(msg: str) -> NoReturn:
    raise RuntimeError(msg)


def slugify_message(msg: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9]+", "_", msg.strip()).strip("_").lower()
    if not slug:
        die("MESSAGE slugified to empty; choose a different MESSAGE")
    return slug


def find_revision_files_for_message(msg: str) -> List[Path]:
    slug = slugify_message(msg)
    return sorted(VERSIONS_DIR.glob(f"*_{slug}.py"))


def newest_revision_file() -> Path:
    files = sorted(VERSIONS_DIR.glob("*.py"), key=lambda p: p.stat().st_mtime, reverse=True)
    if not files:
        die(f"No revision files found in {VERSIONS_DIR}")
    return files[0]


def inject_sql_into_revision(rev_path: Path, up_sql: str, down_sql: str) -> None:
    """
    Replace bodies of upgrade() and downgrade() in a newly generated Alembic revision file
    with raw op.execute() blocks containing provided SQL.
    """
    text = rev_path.read_text()

    if "def upgrade" not in text or "def downgrade" not in text:
        die(f"Unexpected Alembic revision format (missing upgrade/downgrade): {rev_path}")

    up_block = f'    op.execute(r"""\n{up_sql.rstrip()}\n    """)\n'
    down_block = f'    op.execute(r"""\n{down_sql.rstrip()}\n    """)\n'

    # Replace upgrade body (everything between def upgrade: and def downgrade)
    m: Optional[re.Match[str]] = re.search(
        r"(def\s+upgrade\b[^\n]*:\n)(.*?)(\ndef\s+downgrade\b)",
        text,
        flags=re.DOTALL,
    )
    if m is None:
        die(f"Could not locate upgrade() block in: {rev_path}")

    text = text[: m.start(1)] + m.group(1) + up_block + m.group(3) + text[m.end(3) :]

    # Replace downgrade body (everything after def downgrade: to EOF)
    m2: Optional[re.Match[str]] = re.search(
        r"(def\s+downgrade\b[^\n]*:\n)(.*)\Z",
        text,
        flags=re.DOTALL,
    )
    if m2 is None:
        die(f"Could not locate downgrade() block in: {rev_path}")

    text = text[: m2.start(1)] + m2.group(1) + down_block
    rev_path.write_text(text)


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

    return [r[0] for r in rows]


def alembic_cmd_upgrade(dbname: str) -> List[str]:
    return [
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


def alembic_upgrade_tenant(dbname: str) -> None:
    cmd = alembic_cmd_upgrade(dbname)
    print(f"==> upgrading tenant db: {dbname} (profile={PROFILE})")
    subprocess.check_call(cmd)


def print_plan(tenants: List[str]) -> None:
    slug = slugify_message(MESSAGE)
    existing = find_revision_files_for_message(MESSAGE)

    print("\n====================")
    print("DRY RUN (APPLY=False)")
    print("====================")
    print("No files or databases will be modified.\n")

    print(f"Profile:         {PROFILE}")
    print(f"Tenant alembic:   {ALEMBIC_INI}")
    print(f"Versions dir:     {VERSIONS_DIR}")
    print(f"Global schema:    {GLOBAL_DB}\n")

    print(f"Would create revision message: {MESSAGE!r}")
    print(f"Expected filename suffix:      _{slug}.py")
    if existing:
        print("\nWARNING: A revision file already exists for this MESSAGE slug:")
        for p in existing:
            print(f"  - {p}")
        print("If you run APPLY=True with the same MESSAGE, this script will refuse to create a duplicate.\n")

    print("Would inject SQL into the new revision:")
    print(f"  UP_SQL bytes:   {len(UP_SQL.encode('utf-8'))}")
    print(f"  DOWN_SQL bytes: {len(DOWN_SQL.encode('utf-8'))}\n")

    if not tenants:
        print(f"Would query active tenants from {GLOBAL_DB}.tenants -> none found.\n")
        return

    print(f"Would upgrade {len(tenants)} tenants: {', '.join(tenants)}\n")
    for dbname in tenants:
        cmd = " ".join(alembic_cmd_upgrade(dbname))
        print(f"  {cmd}")
    print()


def validate_inputs() -> None:
    if not MESSAGE.strip():
        die("MESSAGE is empty in ops/ddl_spec.py")
    if not UP_SQL.strip():
        die("UP_SQL is empty in ops/ddl_spec.py")
    if not DOWN_SQL.strip():
        die("DOWN_SQL is empty in ops/ddl_spec.py")
    if not VERSIONS_DIR.exists():
        die(f"VERSIONS_DIR not found: {VERSIONS_DIR} (run from backend/?)")
    if PROFILE not in DB_CONNECT:
        die(f"PROFILE {PROFILE!r} not found in DB_CONNECT (backend/lib/var.py)")


def main() -> int:
    validate_inputs()

    # Read-only tenant discovery is allowed even in DRY RUN so you can see the real plan.
    tenants = fetch_active_tenant_dbs()

    if not APPLY:
        print_plan(tenants)
        return 0

    # LIVE RUN: refuse duplicates for same MESSAGE slug (prevents revision spam).
    existing = find_revision_files_for_message(MESSAGE)
    if existing:
        die(
            "Refusing to create a duplicate revision for this MESSAGE slug.\n"
            "Existing revision file(s):\n"
            + "\n".join([f"  - {p}" for p in existing])
            + "\n\nIf you intended a new change, update MESSAGE in ops/ddl_spec.py."
        )

    print(f"Creating tenant revision: {MESSAGE!r}")
    subprocess.check_call(["alembic", "-c", ALEMBIC_INI, "revision", "-m", MESSAGE])

    # Tiny delay so filesystem mtime ordering is reliable
    time.sleep(0.2)

    rev_path = newest_revision_file()
    inject_sql_into_revision(rev_path, UP_SQL, DOWN_SQL)
    print(f"Revision created + SQL injected:\n  {rev_path}")

    if not tenants:
        print(f"No active tenants found in {GLOBAL_DB}.tenants (profile={PROFILE}). Nothing to do.")
        return 0

    print(f"\nAPPLY=True: upgrading {len(tenants)} tenants: {', '.join(tenants)}\n")
    for db in tenants:
        alembic_upgrade_tenant(db)

    print("\nAll tenant upgrades complete.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        print("\nInterrupted.")
        raise SystemExit(130)
    except subprocess.CalledProcessError as e:
        print(f"\nERROR: command failed with exit code {e.returncode}")
        raise SystemExit(e.returncode)
    except Exception as e:
        print(f"\nERROR: {e}")
        raise SystemExit(1)
