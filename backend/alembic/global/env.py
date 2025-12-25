from __future__ import annotations

import sys
from pathlib import Path

from alembic import context
from sqlalchemy import engine_from_config, pool
from backend.lib.var import get_pipeline
from backend.lib.db import get_mysql_dsn

config = context.config

def run_migrations_online() -> None:
    connect_key = get_pipeline()
    url = get_mysql_dsn(connect_key=connect_key, db_schema='g_sw')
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
            version_table="alembic_version_global",
        )
        with context.begin_transaction():
            context.run_migrations()


run_migrations_online()
