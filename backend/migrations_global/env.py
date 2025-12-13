from alembic import context
from sqlalchemy import engine_from_config, pool
from lib.var import DB_CONNECT

config = context.config

PROFILE = "sw_tunnel"
DBNAME  = "g_sw"

c = DB_CONNECT[PROFILE]
url = f'{c["driver"]}://{c["user"]}:{c["password"]}@{c["host"]}:{c["port"]}/{DBNAME}'
config.set_main_option("sqlalchemy.url", url)

def run_migrations_online():
    section = config.get_section(config.config_ini_section) or {}
    connectable = engine_from_config(
        section,
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    with connectable.connect() as connection:
        context.configure(connection=connection)

        with context.begin_transaction():
            context.run_migrations()

run_migrations_online()
