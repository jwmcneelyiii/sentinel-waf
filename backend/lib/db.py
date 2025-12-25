import pymysql
from urllib.parse import quote
from backend.lib.var import get_db_connect, get_pipeline

def mysql_connect(connect_key: str, schema: str):

    cfg = get_db_connect(connect_key)

    return pymysql.connect(
        host=cfg["host"],
        port=cfg["port"],
        user=cfg["user"],
        password=cfg["password"],
        database=schema,
        autocommit=False,
        charset="utf8mb4",
    )

def get_mysql_connect_global():
    connect_key = get_pipeline()
    return mysql_connect(connect_key=connect_key, schema='g_sw')

def get_mysql_dsn(connect_key: str, db_schema: str) -> str:
    """
    Optional helper for Alembic / SQLAlchemy tooling.

    Note: credentials are URL-encoded to avoid DSN breakage when passwords
    contain reserved URL characters (:@/ etc).
    """
    db = get_db_connect(connect_key)
    user = quote(str(db["user"]), safe="")
    password = quote(str(db["password"]), safe="")
    host = db["host"]
    port = int(db["port"])
    return f"mysql+pymysql://{user}:{password}@{host}:{port}/{db_schema}"