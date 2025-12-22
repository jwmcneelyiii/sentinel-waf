import pymysql
from backend.lib.var import DB_CONNECT


def mysql_connect(env: str, database: str):
    if env not in DB_CONNECT:
        raise ValueError(f"Unknown DB environment: {env}")

    cfg = DB_CONNECT[env]

    return pymysql.connect(
        host=cfg["host"],
        port=cfg["port"],
        user=cfg["user"],
        password=cfg["password"],
        database=database,
        autocommit=False,
        charset="utf8mb4",
    )
