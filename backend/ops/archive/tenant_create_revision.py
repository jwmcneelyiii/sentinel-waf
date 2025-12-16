#!/usr/bin/env python3
"""
Create an Alembic tenant revision and inject raw SQL into upgrade/downgrade.

Workflow:
1) Write SQL in .up.sql / .down.sql files
2) Run this script
3) Review the generated revision file
4) Run tenant_upgrade.py
"""

from __future__ import annotations

import subprocess
from pathlib import Path
import sys
import time


# =========================
# CONFIG – edit these
# =========================
MESSAGE = "create waf_flattened"

UP_SQL_PATH = Path("ddl/tenant/create_waf_flattened.up.sql")
DOWN_SQL_PATH = Path("ddl/tenant/create_waf_flattened.down.sql")

ALEMBIC_INI = "alembic_tenant.ini"
VERSIONS_DIR = Path("migrations_tenant/versions")
# =========================


def read_sql(path: Path) -> str:
    if not path.exists():
        raise FileNotFoundError(path)
    return path.read_text().strip()


def newest_revision_file() -> Path:
    files = sorted(VERSIONS_DIR.glob("*.py"), key=lambda p: p.stat().st_mtime, reverse=True)
    if not files:
        raise RuntimeError("No revision files found")
    return files[0]


def inject_sql(revision_path: Path, up_sql: str, down_sql: str) -> None:
    text = revision_path.read_text()

    if "def upgrade()" not in text or "def downgrade()" not in text:
        raise RuntimeError("Unexpected revision file format")

    def block(sql: str) -> str:
        return f'    op.execute(r"""\n{sql}\n    """)'

    # replace empty bodies
    text = text.replace(
        "def upgrade():\n    pass",
        f"def upgrade():\n{block(up_sql)}"
    )

    text = text.replace(
        "def downgrade():\n    pass",
        f"def downgrade():\n{block(down_sql)}"
    )

    revision_path.write_text(text)


def main() -> int:
    up_sql = read_sql(UP_SQL_PATH)
    down_sql = read_sql(DOWN_SQL_PATH)

    print("Creating Alembic revision...")
    subprocess.check_call([
        "alembic",
        "-c",
        ALEMBIC_INI,
        "revision",
        "-m",
        MESSAGE,
    ])

    # tiny sleep to avoid FS timestamp weirdness
    time.sleep(0.2)

    rev = newest_revision_file()
    inject_sql(rev, up_sql, down_sql)

    print(f"Revision created and populated:\n  {rev}")
    print("\nNEXT:")
    print("  1) Open the revision file and review it")
    print("  2) Run ops/tenant_upgrade.py")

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
