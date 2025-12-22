from __future__ import annotations

import sys
from pathlib import Path

from alembic import context
from sqlalchemy import engine_from_config, pool

# Ensure backend/ is on sys.path so "from backend.lib.var import DB_CONNECT" works
# env.py is at: backend/alembic/global/env.py
BACKEND_DIR = Path(__file__).resolve().parents[2]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from backend.lib.var import DB_CONNECT  # noqa: E402

config = context.config


def _require_x(key: str) -> str:
    x = context.get_x_argument(as_dictionary=True)
    val = x.get(key)
    if not val:
        raise RuntimeError(f"Missing required -x {key}=... (e.g. -x pipe=dev)")
    return val


def _build_url() -> str:
    pipe = _require_x("pipe")      # dev|stg|prd
    dbname = _require_x("dbname")  # t_env, t_tn, t_<tenant>...

    if pipe not in DB_CONNECT:
        raise RuntimeError(
            f"Unknown pipe '{pipe}'. Expected one of: {', '.join(DB_CONNECT.keys())}"
        )

    c = DB_CONNECT[pipe]

    return (
        f"mysql+pymysql://{c['user']}:{c['password']}"
        f"@{c['host']}:{int(c['port'])}/{dbname}?charset=utf8mb4"
    )


def run_migrations_online() -> None:
    url = _build_url()
    config.set_main_option("sqlalchemy.url", url)

    section = config.get_section(config.config_ini_section)
    assert section is not None

    # IMPORTANT: make sure engine_from_config sees the dynamic URL
    section["sqlalchemy.url"] = url

    connectable = engine_from_config(
        section,
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            version_table="alembic_version_tenant",
        )
        with context.begin_transaction():
            context.run_migrations()


run_migrations_online()
