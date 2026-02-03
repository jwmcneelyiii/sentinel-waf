import pymysql
from urllib.parse import quote
from backend.lib.var import get_db_connect, get_pipeline
from backend.lib.errors import RetryableError, AbortJobError

def mysql_connect(connect_key: str, schema: str):

    cfg = get_db_connect(connect_key)

    try:
        return pymysql.connect(
            host=cfg["host"],
            port=cfg["port"],
            user=cfg["user"],
            password=cfg["password"],
            database=schema,
            autocommit=False,
            charset="utf8mb4",
        )
    except pymysql.err.OperationalError as e:
        # Network, auth, server down, wrong creds, etc.
        raise AbortJobError(
            f"MySQL connect failed "
            f"(key={connect_key}, host={cfg['host']}, port={cfg['port']}, db={schema})"
        ) from e

    except pymysql.MySQLError as e:
        # Other MySQL-level failures
        raise AbortJobError(
            f"MySQL error "
            f"(key={connect_key}, db={schema}): {e.__class__.__name__}"
        ) from e

    except Exception as e:
        # Unexpected (programming / environment)
        raise AbortJobError(
            f"Unexpected DB error (key={connect_key}, db={schema})"
        ) from e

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