from __future__ import annotations

import sys
from pathlib import Path

from alembic import context
from sqlalchemy import engine_from_config, pool, text
# from backend.lib.var import get_pipeline
from backend.lib.db import get_mysql_dsn

config = context.config

def _require_x(key: str) -> str:
    x = context.get_x_argument(as_dictionary=True)
    val = x.get(key)
    if not val:
        raise RuntimeError(f"Missing required -x {key}=... (e.g. -x pipe=dev)")
    return val

def run_migrations_online() -> None:
    pipe = _require_x("pipe")  # dev|stg|prd
    schema = _require_x('dbname')
    connect_key = pipe
    url = get_mysql_dsn(connect_key=connect_key, db_schema=schema)
    print(f"tenant env.py mysql_dsn: {url}")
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
        db = connection.execute(text("SELECT DATABASE()")).scalar()
        print(f"tenant env.py SELECT DATABASE(): {db}")

    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            version_table="alembic_version_tenant",
        )
        with context.begin_transaction():
            context.run_migrations()


run_migrations_online()
