print(">>> env.py loaded")

from alembic import context
from sqlalchemy import engine_from_config, pool

config = context.config

# hardcode for tutorial
config.set_main_option(
    "sqlalchemy.url",
    "mysql+pymysql://admin:wafsent3304@127.0.0.1:3307/t_tutorial"
)

print(">>> ALEMBIC URL:", config.get_main_option("sqlalchemy.url"))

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
